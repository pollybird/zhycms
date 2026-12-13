"""前台路由：首页、栏目、文章、根文件（favicon/robots/sitemap）。
升级点：
  - 模块8：缓存装饰器（基于 Flask-Caching）作用在首页/栏目/文章页面，Setting TTL 控制
  - 模块8：伪静态 URL（seo_rewrite_enable=on 时生效 /<slug>.html /article-<aid>.html）
  - 模块8：sitemap.xml 读取 Setting 的 changefreq/priority 配置（栏目/文章分别）
  - 模块8：robots.txt 追加 Setting.seo_robots_custom 自定义文本
  - 模块8：图片缺省时注入默认 ALT（Setting.seo_image_alt_default）
  - 工作流：所有前台公开 Article 查询强制 status=STATUS_PUBLISHED（防御式，和 is_enabled 等价）
"""
import hmac
import os
import re
import time
from datetime import datetime
from functools import wraps
from urllib.parse import urlencode

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, session, current_app, jsonify, send_from_directory
)

from ..extensions import db
from ..models.column import Column, ColumnField
from ..models.article import Article, ArticleFieldValue
from ..models.fragment import Fragment
# 自定义表单 v2.3.0 起转为内置插件 plugins/form，前台 /form/<slug> 路由由插件蓝本提供
from ..models.setting import Setting
from ..models.workflow import STATUS_PUBLISHED
from ..utils.themes import (
    theme_template, get_column_template, get_active_theme,
    THEMES_DIR, THEME_SLUG_RE,
)
from ..utils.captcha import generate_captcha
from ..utils.helpers import safe_int
from ..sites import current_site_id, current_site
from . import frontend_bp


def frontend_pager_url(column, page):
    """前台列表分页 URL 生成（模块8 伪静态适配）。

    - seo_rewrite_enable=on：第一页 /{slug}.html，第 N 页 /{slug}-{N}.html
    - 关闭：/column/{slug}?page=N（动态查询参数，原有行为）
    供 Jinja 全局使用（8 个主题列表模板的分页链接统一走这里）。
    """
    try:
        page = int(page or 1)
    except (TypeError, ValueError):
        page = 1
    if Setting.get('seo_rewrite_enable') == 'on':
        if page <= 1:
            return f'/{column.slug}.html'
        return f'/{column.slug}-{page}.html'
    return url_for('frontend.column_detail', slug=column.slug, page=page)


# ============================================================
# 模块8：缓存 / 伪静态 / 图片ALT 工具
# ============================================================

def _cache_enabled():
    return Setting.get('cache_enable') == 'on'


def _frontend_authenticated():
    """当前访客是否为已登录的前台用户（由启用的插件守卫提供，无守卫恒 False）。"""
    try:
        from ..plugin_system import frontend_guard
        guard = frontend_guard()
        return bool(guard and guard['is_authenticated']())
    except Exception as e:
        # 插件隔离：前台登录守卫不可用时按未登录处理
        current_app.logger.warning('读取前台登录守卫失败：%s', e)
        return False


def _member_only_redirect(column):
    """member_only 栏目对未登录前台访客返回登录跳转 Response，否则 None。"""
    if not getattr(column, 'member_only', False):
        return None
    try:
        from ..plugin_system import frontend_guard
        guard = frontend_guard()
    except Exception as e:
        current_app.logger.warning('读取前台登录守卫失败（栏目 %s）：%s', column.id, e)
        guard = None
    # 没有插件提供前台登录能力时该字段不生效（保持核心可独立运行）
    if guard is None or guard['is_authenticated']():
        return None
    login_url = '/'
    try:
        login_url = guard['login_url']()
    except Exception as e:
        current_app.logger.warning('插件登录地址生成失败，回退首页：%s', e)
    nxt = request.full_path if request.query_string else request.path
    sep = '&' if '?' in login_url else '?'
    return redirect(f'{login_url}{sep}next={nxt}')


def _try_cache(key, ttl_setting_key, default_ttl=600, view_arg=None):
    """页面缓存装饰器（简易）：根据 Setting.cache_enable 开关决定是否走缓存。

    v3.1.3 M8（GitCode issue #3）：view_arg 指定视图参数中的文章 id 形参名。
    整页缓存命中时视图函数体不会执行，原实现导致浏览量在缓存窗口内不增长；
    命中路径改为显式调用 _incr_view 累加（缓存页本身不含实时计数，
    增量由调度器/阈值合并回 DB）。
    """
    from ..extensions import cache

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            if not _cache_enabled():
                return view_func(*args, **kwargs)
            # v2.6.4：已登录的前台用户（如会员）不读不写整页缓存，
            # 避免其可见的 member_only 栏目内容/导航与游客缓存串页
            if _frontend_authenticated():
                return view_func(*args, **kwargs)
            try:
                ttl = int(Setting.get(ttl_setting_key, default_ttl))
            except (TypeError, ValueError):
                ttl = default_ttl
            # v3.3.4：只把白名单查询参数纳入缓存键。原先拼接完整 query_string，
            # 公开站点被爬虫带随机参数访问时会制造海量唯一缓存键，拖慢缓存清理。
            cache_key = f'frontend/site{current_site_id()}/{key}/' + '/'.join(
                [str(v) for v in args] + [f'{k}={v}' for k, v in sorted(kwargs.items())]
            )
            extra_args = [(k, request.args[k]) for k in ('page',) if k in request.args]
            if extra_args:
                cache_key += '?' + urlencode(extra_args)
            # v2.5.0：缓存键包含当前 locale，避免不同语言命中同一缓存
            try:
                from ..i18n import select_locale
                cache_key += '|loc=' + select_locale()
            except Exception as e:
                current_app.logger.warning('前台缓存键附加语言失败：%s', e)
            # v2.6.3：缓存键包含当前主题，主题切换后新旧主题绝不串页
            # （多 worker / 缓存清理失败时的纵深防御，正常切换仍由后台主动 cache.clear）
            try:
                cache_key += '|theme=' + get_active_theme()
            except Exception as e:
                current_app.logger.warning('前台缓存键附加主题失败：%s', e)
            try:
                cached = cache.get(cache_key)
                if cached is not None:
                    # v3.1.3 M8：缓存命中同样累计浏览量（写放大由合并机制收口）
                    if view_arg is not None and view_arg in kwargs:
                        _incr_view(kwargs[view_arg])
                    return cached
            except Exception as e:
                current_app.logger.warning('前台缓存读取失败：%s', e)
            resp = view_func(*args, **kwargs)
            try:
                cache.set(cache_key, resp, timeout=ttl)
            except Exception as e:
                current_app.logger.warning('前台缓存写入失败：%s', e)
            return resp
        return wrapper
    return decorator


# ---- v3.1.3 M8：浏览量缓存累加 + 合并回 DB（GitCode issue #3）----

# v3.2.2 站群：待合并浏览量按站点分键，避免多站点共用一个键导致
# 计数互相覆盖/合并到错误站点。
# 待合并增量达到该值时在请求内直接触发合并（多 worker 无调度器场景兜底）
_VIEW_FLUSH_THRESHOLD = 200
# 兜底过期：调度器长期停止时缓存增量最多滞留 24h，避免内存累积
_VIEW_PENDING_TTL = 86400


def _view_pending_key(site_id=None):
    from ..sites import current_site_id
    sid = current_site_id() if site_id is None else site_id
    return f'article:viewed:pending:site{sid}'


def _incr_view(aid):
    """浏览量计数：优先缓存累加（消除每详情请求一次写事务）；
    缓存不可用时回落旧行为直接递增 DB。"""
    from ..extensions import cache
    from ..sites import current_site_id

    sid = current_site_id()
    key = _view_pending_key(sid)
    try:
        pending = cache.get(key)
        pending = dict(pending) if isinstance(pending, dict) else {}
        pending[aid] = pending.get(aid, 0) + 1
        cache.set(key, pending, timeout=_VIEW_PENDING_TTL)
        if sum(pending.values()) >= _VIEW_FLUSH_THRESHOLD:
            _flush_site_views(sid)
    except Exception as e:
        # 浏览计数隔离：缓存不可用时回退直接递增 DB，不影响页面响应
        current_app.logger.warning('浏览量缓存累加失败，回退 DB 递增：%s', e)
        try:
            article = Article.query.filter_by(
                id=aid, site_id=sid).first()
            if article is not None:
                article.viewed = (article.viewed or 0) + 1
                db.session.commit()
        except Exception as e2:
            db.session.rollback()
            current_app.logger.warning('浏览量 DB 递增失败（文章 %s）：%s', aid, e2)


def _flush_site_views(site_id):
    """把指定站点的浏览量增量合并回 DB。"""
    from ..extensions import cache
    from sqlalchemy import func

    key = _view_pending_key(site_id)
    try:
        pending = cache.get(key)
    except Exception as e:
        current_app.logger.warning('读取待合并浏览量失败：%s', e)
        return
    if not isinstance(pending, dict) or not pending:
        return
    try:
        cache.delete(key)
    except Exception as e:
        current_app.logger.warning('清理待合并浏览量键失败：%s', e)
        return
    try:
        for aid, n in pending.items():
            if not n:
                continue
            db.session.query(Article).filter(
                Article.id == aid, Article.site_id == site_id).update(
                {Article.viewed: func.coalesce(Article.viewed, 0) + n},
                synchronize_session=False,
            )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.warning('浏览量增量合并回 DB 失败：%s', e)
        # 合并失败：增量放回缓存（与期间新增量合并），等下一轮
        try:
            back = cache.get(key)
            merged = dict(pending)
            if isinstance(back, dict):
                for k, v in back.items():
                    merged[k] = merged.get(k, 0) + v
            cache.set(key, merged, timeout=_VIEW_PENDING_TTL)
        except Exception as e2:
            current_app.logger.warning('浏览量增量回写缓存失败：%s', e2)


def _flush_view_counts():
    """把所有站点的浏览量增量合并回 DB（APScheduler 周期任务 / 阈值触发）。

    先取后删之间存在微小竞态窗口：窗口内到达的增量可能随删除丢失，
    对浏览量这类近似统计可接受（与 issue 方案 A「临时键+过期合并」一致）；
    合并失败时增量放回缓存，避免丢数。

    v3.2.10：多 worker 下用缓存锁保证同一轮只由一方合并，避免重复回写。
    """
    from ..extensions import cache
    from ..models.site import Site

    lock_key = 'zhycms:lock:view_flush'
    try:
        acquired = cache.add(lock_key, '1', timeout=55)
    except Exception as e:
        current_app.logger.warning('浏览量合并锁获取失败，按无锁模式继续：%s', e)
        acquired = True
    if not acquired:
        return
    try:
        try:
            site_ids = [s.id for s in Site.active_sites()]
        except Exception as e:
            current_app.logger.warning('读取站点列表失败，仅合并默认站点：%s', e)
            site_ids = [0]
        for sid in site_ids or [0]:
            _flush_site_views(sid)
    finally:
        try:
            cache.delete(lock_key)
        except Exception as e:
            current_app.logger.warning('浏览量合并锁释放失败：%s', e)


def _inject_default_alt(html):
    """模块8：把 HTML 中 <img ... alt="" 或缺失 alt> 的 alt 补充为 Setting 默认值。"""
    if not html:
        return html
    default_alt = Setting.get('seo_image_alt_default') or ''
    if not default_alt:
        return html
    default_alt = default_alt.replace('"', '&quot;')

    def _rep(match):
        tag = match.group(0)
        if re.search(r'alt\s*=\s*"[^"]+"', tag) or re.search(r"alt\s*=\s*'[^']+'", tag):
            # 已有 alt 属性且非空
            m2 = re.search(r'alt\s*=\s*"([^"]*)"', tag) or re.search(r"alt\s*=\s*'([^']*)'", tag)
            if m2 and m2.group(1).strip():
                return tag
        # 补 alt
        if 'alt=' in tag.lower():
            # 有 alt 但为空字符串：替换其值
            tag_new = re.sub(r'alt\s*=\s*""', f'alt="{default_alt}"', tag)
            tag_new = re.sub(r"alt\s*=\s*''", f"alt='{default_alt}'", tag_new)
            return tag_new
        # 完全缺失：在 <img 后插入
        return re.sub(r'(<img\b)', r'\1 alt="' + default_alt + r'"', tag, count=1, flags=re.IGNORECASE)

    return re.sub(r'<img\b[^>]*>', _rep, html, flags=re.IGNORECASE)


# ============================================================
# 通用辅助
# ============================================================

def _build_nav():
    """构建导航树：启用栏目 + 启用插件贡献的菜单项（追加在树尾）。

    插件菜单项构造为 type='link' 的虚拟外链栏目节点，主题导航宏的
    外链分支（col.name / col.link_url / col.link_target）可直接渲染，
    各主题无需为插件单独改造。
    """
    columns = Column.get_tree_cached(enabled_only=True)
    # v2.6.4：未登录的前台访客看不到 member_only 栏目（有插件守卫时生效）
    if not _frontend_authenticated():
        columns = [c for c in columns if not getattr(c, 'member_only', False)]
    tree = Column.build_nested(columns)
    try:
        from ..plugin_system import plugin_frontend_menus
        from types import SimpleNamespace
        for m in plugin_frontend_menus():
            fake_col = SimpleNamespace(
                type='link', name=m['label'],
                link_url=m['url'], link_target=m['target'],
            )
            tree.append({'node': fake_col, 'children': []})
    except Exception as e:
        # 插件隔离：插件菜单项构建失败不影响核心导航
        current_app.logger.warning('构建插件前台菜单失败，已跳过：%s', e)
    return tree


def _seo_text(*values):
    """取第一个非空文本值；``None`` / 空白一律归一为空串。

    v3.3.6：``seo`` 上下文此前可能带 Python ``None``（站点列为 NULL、旧数据、
    或自定义主题自建的上下文），模板 ``{{ seo.keywords }}`` 会把它渲染成字面量
    "None"，最终产出 ``<meta name="keywords" content="None">``。在上下文层
    就保证只出字符串，任何主题都不必再写 ``|default``。
    """
    for value in values:
        if value is None:
            continue
        text = value if isinstance(value, str) else str(value)
        if text.strip():
            return text
    return ''


def _seo(column=None, article=None):
    """获取页面 SEO 信息（v2.5.0：按当前 locale 取翻译，无翻译回退主表字段）。

    v3.2.1 站群：基线为「站点 SEO 优先，空值回退全局设置」；
    文章/栏目自身 SEO 仍优先于站点基线。
    v3.3.6：三个字段固定返回字符串，空值一律为 ``''``，不再透出 ``None``。
    """
    from ..utils.i18n_content import t_field
    s = Setting.get_dict()
    site = current_site()
    base = {
        'title': _seo_text(site.seo_title if site is not None else None,
                           s.get('seo_title')),
        'keywords': _seo_text(site.seo_keywords if site is not None else None,
                              s.get('seo_keywords')),
        'description': _seo_text(site.seo_description if site is not None else None,
                                 s.get('seo_description')),
    }
    if article:
        return {
            'title': _seo_text(t_field(article, 'seo_title'),
                               t_field(article, 'title'), base['title']),
            'keywords': _seo_text(t_field(article, 'seo_keywords'), base['keywords']),
            'description': _seo_text(t_field(article, 'seo_description'),
                                     t_field(article, 'summary'), base['description']),
        }
    if column:
        return {
            'title': _seo_text(t_field(column, 'seo_title'),
                               t_field(column, 'name'), base['title']),
            'keywords': _seo_text(t_field(column, 'seo_keywords'), base['keywords']),
            'description': _seo_text(t_field(column, 'seo_description'),
                                     t_field(column, 'summary'), base['description']),
        }
    return base


def check_site_status():
    """站点维护模式拦截（v3.2.1：提升为 app 级 before_request）。

    覆盖前台页面、内容 API 与插件前台蓝本；站点根文件、静态资源、
    healthz 探针与后台（admin/admin_auth）不受影响。
    """
    from ..utils.admin_prefix import load_admin_prefix

    # CORS 预检不能被 503 打断
    if request.method == 'OPTIONS':
        return None
    # 站点根文件与健康探针不受维护模式影响
    if request.endpoint in ('static', 'frontend.favicon', 'frontend.robots',
                            'frontend.sitemap', 'frontend.healthz'):
        return None
    # 后台（含插件后台路由）始终可访问
    if request.blueprint in ('admin', 'admin_auth'):
        return None
    admin_prefix = load_admin_prefix()
    if admin_prefix and request.path.startswith('/' + admin_prefix):
        return None

    site = current_site()
    closed = (site is not None and site.status == 'closed') or \
        Setting.get('site_status') == 'closed'
    if not closed:
        return None

    # 内容 API 返回统一 JSON 503，不返回 HTML 关闭页
    if request.path.startswith('/api/'):
        from ..api.views import api_err
        return api_err(503, '站点维护中，暂时无法访问', http=503)
    return render_template(theme_template('closed'), seo=_seo()), 503


# 首页行业区块：slug → 展示条数（与演示数据栏目对应，缺失栏目返回 (None, [])）
_HOME_SECTION_LIMITS = {
    'products': 8, 'services': 6, 'news': 6, 'cases': 4,
    'courses': 8, 'teachers': 6, 'campus-news': 6,
    'dishes': 8, 'food-news': 6,
}


def _home_section_data():
    """v3.1.3 M9（GitCode issue #3）：首页各栏目区块批量拉取，替代逐栏目子查询。

    原实现 9 个 slug 各发 1~3 条 SQL（栏目 + 子栏目 + 文章），单页首页约 20+ 条；
    收口为 3 条 SQL：目标栏目一次、全部子栏目一次、跨栏目文章一次，内存分组取前 N。
    返回 {slug: (col_or_None, articles)}，模板上下文契约与原 _home_column_articles 一致。
    """
    slugs = list(_HOME_SECTION_LIMITS)
    sid = current_site_id()
    cols = Column.query.filter(
        Column.slug.in_(slugs),
        Column.site_id == sid,
        Column.is_enabled == True,
        Column.is_deleted == False,
    ).all()
    parent_ids = [c.id for c in cols]
    child_ids_by_parent = {}
    if parent_ids:
        for ch in Column.query.filter(
            Column.parent_id.in_(parent_ids),
            Column.site_id == sid,
            Column.is_deleted == False,
            Column.is_enabled == True,
        ).all():
            child_ids_by_parent.setdefault(ch.parent_id, []).append(ch.id)

    all_ids = set(parent_ids)
    for ids in child_ids_by_parent.values():
        all_ids.update(ids)
    articles_by_col = {}
    if all_ids:
        for a in Article.query.filter(
            Article.column_id.in_(all_ids),
            Article.site_id == sid,
            Article.is_deleted == False,
            Article.status == STATUS_PUBLISHED,
        ).order_by(Article.sort_order.desc(), Article.published_at.desc()).all():
            articles_by_col.setdefault(a.column_id, []).append(a)

    result = {}
    col_by_slug = {c.slug: c for c in cols}
    for slug, limit in _HOME_SECTION_LIMITS.items():
        col = col_by_slug.get(slug)
        if col is None:
            result[slug] = (None, [])
            continue
        arts = list(articles_by_col.get(col.id, []))
        for cid in child_ids_by_parent.get(col.id, []):
            arts.extend(articles_by_col.get(cid, []))
        # 父+子栏目合并后重排：sort_order 降序 → published_at 降序（与原单栏目查询序一致）
        arts.sort(key=lambda a: (a.sort_order or 0, a.published_at or datetime.min),
                  reverse=True)
        result[slug] = (col, arts[:limit])
    return result


# ============================================================
# 首页（模块8缓存：cache_ttl_index）
# ============================================================

def _builder_published(scope, column_id=None):
    """v3.0.0：取已发布构建布局（无则 None），集中一处便于视图双轨分支。"""
    try:
        from ..builder.service import get_published_layout
        return get_published_layout(scope, column_id)
    except Exception:
        current_app.logger.exception('构建器布局读取失败，回退手写模板')
        return None


def _render_builder(layout, page_ctx):
    """v3.0.0：渲染构建器页面（继承当前主题 base.html）。"""
    from ..builder.renderer import render_builder_page
    return render_builder_page(layout, page_ctx)


@frontend_bp.route('/')
@_try_cache('index', 'cache_ttl_index', 600)
def index():
    nav = _build_nav()

    # v3.0.0：首页存在已发布构建布局时走构建器，否则保持手写模板（双轨兜底）
    home_layout = _builder_published('home')
    if home_layout is not None:
        return _render_builder(home_layout, {
            'scope': 'home', 'nav': nav, 'seo': _seo(),
        })

    top_pages = Column.query.filter_by(
        parent_id=None, type='page', is_enabled=True, is_deleted=False,
        site_id=current_site_id()
    ).order_by(Column.sort_order.desc()).first()

    # 友情链接改由 friend_link 插件提供（模板全局函数 friend_links()，禁用时返回 []）

    # v3.1.3 M9：前 3 个 list 栏目的最新文章批量拉取，替代逐栏目子查询
    list_columns = Column.query.filter_by(
        type='list', is_enabled=True, is_deleted=False, site_id=current_site_id()
    ).all()
    latest_articles = []
    latest_cols = list_columns[:3]
    if latest_cols:
        lc_ids = [c.id for c in latest_cols]
        by_col = {}
        for a in Article.query.filter(
            Article.column_id.in_(lc_ids),
            Article.site_id == current_site_id(),
            Article.is_deleted == False,
            Article.status == STATUS_PUBLISHED,
        ).order_by(Article.published_at.desc()).all():
            by_col.setdefault(a.column_id, []).append(a)
        for col in latest_cols:
            for a in by_col.get(col.id, [])[:5]:
                latest_articles.append((col, a))

    # v3.1.3 M9：行业主题首页数据批量拉取（原 9 次 _home_column_articles → 3 条 SQL）
    sections = _home_section_data()
    about_col = Column.query.filter_by(
        slug='about', is_enabled=True, is_deleted=False, site_id=current_site_id()
    ).first()
    products_col, products = sections['products']
    services_col, services = sections['services']
    news_col, news = sections['news']
    cases_col, cases = sections['cases']
    courses_col, courses = sections['courses']
    teachers_col, teachers = sections['teachers']
    campus_news_col, campus_news = sections['campus-news']
    dishes_col, dishes = sections['dishes']
    food_news_col, food_news = sections['food-news']

    # 图片默认 ALT 注入（对内容型单页的 page_content，留空由单页渲染处处理）
    return render_template(
        theme_template('index'),
        nav=nav,
        first_page=top_pages, latest_articles=latest_articles,
        about_col=about_col,
        products_col=products_col, products=products,
        services_col=services_col, services=services,
        news_col=news_col, news=news,
        cases_col=cases_col, cases=cases,
        courses_col=courses_col, courses=courses,
        teachers_col=teachers_col, teachers=teachers,
        campus_news_col=campus_news_col, campus_news=campus_news,
        dishes_col=dishes_col, dishes=dishes,
        food_news_col=food_news_col, food_news=food_news,
        seo=_seo()
    )


# ============================================================
# 模块8：伪静态 URL（仅 seo_rewrite_enable=on 时启用）
# ============================================================

@frontend_bp.route('/<slug>.html')
def rewrite_column(slug):
    """伪静态：/about.html → /column/about；仅 seo_rewrite_enable=on 生效，否则 404。"""
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    return column_detail(slug)


@frontend_bp.route('/<slug>-<int:page>.html')
def rewrite_column_page(slug, page):
    """伪静态列表分页：/about-2.html → /column/about?page=2。

    Werkzeug 对静态段更多的规则优先匹配（已实测）：
    - /about.html          → rewrite_column
    - /about-2.html        → 本视图（slug='about', page=2）
    - /news-2024-2.html    → 本视图（slug='news-2024', page=2），含 -数字 的 slug 不会误切
    """
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    if page <= 1:
        # /about-1.html 与 /about.html 等价，规范到不带分页后缀的 URL
        return redirect(f'/{slug}.html')
    return column_detail(slug, page=page)


@frontend_bp.route('/article-<int:aid>.html')
def rewrite_article(aid):
    """伪静态：/article-123.html。"""
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)
    col = Column.query.filter_by(id=article.column_id, site_id=current_site_id()).first()
    if col is None or col.is_deleted or not col.is_enabled:
        abort(404)
    # 直接按栏目详情渲染，避免跳回动态参数 URL（伪静态的意义就在于此）
    return article_detail(col.slug, aid)


# ============================================================
# 栏目详情
# ============================================================

@frontend_bp.route('/column/<slug>')
@_try_cache('column', 'cache_ttl_column', 600)
def column_detail(slug, page=None):
    col = Column.query.filter_by(
        slug=slug, is_deleted=False, site_id=current_site_id()).first_or_404()
    if not col.is_enabled:
        abort(404)

    # v2.6.4：member_only 栏目仅登录前台会员可访问（跳转在父栏目/链接处理之前）
    denied = _member_only_redirect(col)
    if denied is not None:
        return denied

    nav = _build_nav()

    # 链接栏目：直接跳转
    if col.type == 'link':
        return redirect(col.link_url or '/')

    # 父栏目：根据模式处理
    if col.is_parent:
        children = col.children.filter_by(
            is_deleted=False, is_enabled=True, site_id=col.site_id
        ).order_by(
            Column.sort_order.desc(), Column.created_at.desc()
        ).all()
        if not children:
            abort(404)
        if col.parent_mode == 'first_child':
            return redirect(url_for('frontend.column_detail', slug=children[0].slug))
        return render_template(
            theme_template('column_children'),
            column=col, children=children, nav=nav, seo=_seo(column=col)
        )

    # 叶子栏目
    if col.type == 'page':
        fields = col.fields.filter_by(
            is_deleted=False, is_frontend_visible=True
        ).order_by(ColumnField.sort_order.desc()).all()
        # 模块8：对单页 HTML 注入默认 ALT（在临时副本上改，避免污染 ORM identity_map 中的真实对象）
        render_col = col
        if col.page_content:
            from copy import copy as _shallow_copy
            render_col = _shallow_copy(col)
            render_col.page_content = _inject_default_alt(col.page_content)
        # v3.0.0：单页构建布局优先，无布局回退手写模板
        page_layout = _builder_published('page', col.id)
        if page_layout is not None:
            return _render_builder(page_layout, {
                'scope': 'page', 'column': render_col, 'fields': fields,
                'nav': nav, 'seo': _seo(column=col),
            })
        tpl = get_column_template(col, 'page')
        return render_template(
            theme_template(tpl),
            column=render_col, fields=fields, nav=nav, seo=_seo(column=col)
        )
    elif col.type == 'list':
        # 分页来源：伪静态路由直接传参（/about-2.html）或查询参数（/column/about?page=2）
        if page is None:
            page = request.args.get('page', 1)
        try:
            page = max(int(page), 1)
        except (TypeError, ValueError):
            page = 1
        per_page = col.page_size or 10
        pagination = Article.query.filter_by(
            column_id=col.id, site_id=col.site_id,
            is_deleted=False, status=STATUS_PUBLISHED
        ).order_by(
            Article.sort_order.desc(), Article.published_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)
        # v3.0.0：列表构建布局优先（分页状态随请求上下文注入），无布局回退手写模板
        list_layout = _builder_published('list', col.id)
        if list_layout is not None:
            return _render_builder(list_layout, {
                'scope': 'list', 'column': col,
                'articles': pagination.items, 'pagination': pagination,
                'nav': nav, 'seo': _seo(column=col),
            })
        tpl = get_column_template(col, 'list')
        return render_template(
            theme_template(tpl),
            column=col, articles=pagination.items, pagination=pagination,
            nav=nav, seo=_seo(column=col)
        )

    abort(404)


# ============================================================
# 文章详情
# ============================================================

@frontend_bp.route('/column/<slug>/article/<int:aid>')
@_try_cache('article', 'cache_ttl_article', 900, view_arg='aid')
def article_detail(slug, aid):
    col = Column.query.filter_by(
        slug=slug, is_deleted=False, site_id=current_site_id()).first_or_404()
    article = Article.query.filter_by(
        id=aid, site_id=current_site_id()).first_or_404()
    if article.column_id != col.id or article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)

    # v2.6.4：会员栏目的文章同样仅登录前台会员可访问
    denied = _member_only_redirect(col)
    if denied is not None:
        return denied

    # v3.1.3 M8：浏览量走缓存累加 + 调度器周期合并，消除每详情请求一次写事务
    _incr_view(aid)

    nav = _build_nav()
    fields = col.fields.filter_by(is_deleted=False, is_frontend_visible=True).order_by(
        ColumnField.sort_order.desc()
    ).all()

    # 侧边栏最新文章
    latest_articles = col.articles.filter_by(
        is_deleted=False, status=STATUS_PUBLISHED, site_id=col.site_id
    ).order_by(Article.published_at.desc()).limit(8).all()

    # 上一篇/下一篇
    prev_article = Article.query.filter(
        Article.column_id == col.id,
        Article.site_id == col.site_id,
        Article.is_deleted == False,
        Article.status == STATUS_PUBLISHED,
        Article.id < article.id
    ).order_by(Article.id.desc()).first()
    next_article = Article.query.filter(
        Article.column_id == col.id,
        Article.site_id == col.site_id,
        Article.is_deleted == False,
        Article.status == STATUS_PUBLISHED,
        Article.id > article.id
    ).order_by(Article.id.asc()).first()

    # 模块8：对正文内容、摘要注入默认图片ALT（临时副本，不污染 ORM 对象）
    from copy import copy as _shallow_copy
    render_article = _shallow_copy(article)
    if render_article.content:
        render_article.content = _inject_default_alt(article.content)
    if render_article.summary:
        render_article.summary = _inject_default_alt(article.summary)
    # v2.5.0：浅拷贝不复制 ORM 关系，需手动带上 translations 供 t() 多语言取值
    render_article.translations = article.translations

    # v3.0.0：文章详情构建布局优先（栏目级 → 全局默认），无布局回退手写模板
    article_layout = _builder_published('article', col.id)
    if article_layout is not None:
        return _render_builder(article_layout, {
            'scope': 'article', 'column': col, 'article': render_article,
            'fields': fields, 'latest_articles': latest_articles,
            'prev_article': prev_article, 'next_article': next_article,
            'nav': nav, 'seo': _seo(article=article),
        })
    tpl = get_column_template(col, 'detail')
    return render_template(
        theme_template(tpl),
        column=col, article=render_article, fields=fields,
        latest_articles=latest_articles,
        prev_article=prev_article, next_article=next_article,
        nav=nav, seo=_seo(article=article)
    )


# 兼容更短的 URL：/article/<aid>
@frontend_bp.route('/article/<int:aid>')
def article_short(aid):
    article = Article.query.filter_by(
        id=aid, site_id=current_site_id()).first_or_404()
    if article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)
    return redirect(url_for('frontend.article_detail',
                            slug=article.column.slug, aid=article.id))


# ============================================================
# 验证码 / 主题静态资源 / 搜索 / 根文件
# ============================================================

@frontend_bp.route('/captcha')
def captcha():
    code, image_data = generate_captcha()
    session['form_captcha'] = code
    resp = current_app.response_class(image_data, mimetype='image/png')
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    return resp


@frontend_bp.route('/themes/<slug>/<path:filename>')
def theme_asset(slug, filename):
    """主题静态资源：/themes/<主题>/css、js、images、fonts 下的文件。

    主题静态资源随主题目录分发（base.html 通过 current_theme 引用）。
    安全：slug 正则校验 + 仅允许四个资源子目录 + 拒绝 .. 与反斜杠，
    send_from_directory 本身再做一层路径穿越防护。
    """
    if not THEME_SLUG_RE.match(slug or ''):
        abort(404)
    fn = (filename or '').replace('\\', '/')
    if not fn.startswith(('css/', 'js/', 'images/', 'fonts/')):
        abort(404)
    parts = [p for p in fn.split('/') if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        abort(404)
    theme_dir = os.path.join(THEMES_DIR, slug)
    if not os.path.isdir(theme_dir):
        abort(404)
    resp = send_from_directory(theme_dir, '/'.join(parts))
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@frontend_bp.route('/search')
def search():
    """全站搜索（全文搜索 + 中文分词，v2.5.1 起按当前语言检索）。"""
    keyword = (request.args.get('q') or '').strip()
    page = max(safe_int(request.args.get('page'), 1), 1)
    per_page = max(safe_int(Setting.get('search_results_per_page'), 20), 1)
    results = []
    total = 0
    if keyword:
        from ..utils.search import search_articles, build_result_url
        from ..i18n import select_locale
        results, total = search_articles(
            keyword, page=page, per_page=per_page, locale=select_locale(),
            site_id=current_site_id()
        )
    # 为每个结果生成 URL（文章 → 文章详情；产品等插件内容 → 插件路由）
    for r in results:
        r['url'] = build_result_url(r)
    return render_template(
        theme_template('search'), keyword=keyword, results=results,
        total=total, page=page, per_page=per_page,
        nav=_build_nav(), seo=_seo()
    )


@frontend_bp.route('/favicon.ico')
def favicon():
    return send_from_directory(
        os.path.join(current_app.static_folder, 'img'),
        'favicon.ico', mimetype='image/vnd.microsoft.icon'
    )


@frontend_bp.route('/robots.txt')
def robots():
    """爬虫协议：默认规则 + Setting.seo_robots_custom 追加自定义规则。

    v3.3.6：后台前缀脱敏。robots.txt 是公开文件，原样写 ``Disallow: /<前缀>/``
    等于把「改过名的后台地址」直接交给扫描器；改为首尾字母 + 通配符
    （``huangjifeng`` → ``h*g``），既保留对后台路径的屏蔽效果，又不泄露原文。
    """
    from ..utils.admin_prefix import load_admin_prefix, mask_prefix_for_robots

    admin_prefix = mask_prefix_for_robots(load_admin_prefix())
    site_url = request.url_root.rstrip('/')
    lines = [
        'User-agent: *',
        f'Disallow: /{admin_prefix}/',
        'Disallow: /form/',
        'Disallow: /search',
        'Allow: /',
        '',
        f'Sitemap: {site_url}/sitemap.xml',
        '',
    ]
    # 模块8：追加后台自定义的 robots 规则
    extra = Setting.get('seo_robots_custom') or ''
    if extra:
        lines.append('# 自定义规则（来自网站设置→SEO高级）')
        lines.append(extra.rstrip('\n'))
        lines.append('')
    return current_app.response_class(
        '\n'.join(lines), mimetype='text/plain'
    )


@frontend_bp.route('/sitemap.xml')
def sitemap():
    """站点地图：使用 Setting 配置的更新频率与优先级（栏目/文章分开）。
    只收录：首页 + 启用未删除的非外链栏目 + 启用未删除且已发布文章。
    """
    from xml.sax.saxutils import escape

    def _lastmod(dt):
        return dt.strftime('%Y-%m-%d') if dt else ''

    # 模块8：读取 Setting 自定义频率/优先级
    cfg_col_cf = Setting.get('seo_sitemap_changefreq_column') or 'weekly'
    cfg_art_cf = Setting.get('seo_sitemap_changefreq_article') or 'monthly'
    cfg_col_pri = Setting.get('seo_sitemap_priority_column') or '0.8'
    cfg_art_pri = Setting.get('seo_sitemap_priority_article') or '0.6'

    urls = []

    # 首页
    urls.append({
        'loc': url_for('frontend.index', _external=True),
        'lastmod': '',
        'changefreq': 'daily',
        'priority': '1.0',
    })

    # 栏目页（排除链接栏目）
    columns = Column.query.filter(
        Column.site_id == current_site_id(),
        Column.is_enabled == True,
        Column.is_deleted == False,
        Column.type != 'link',
    ).order_by(Column.sort_order.desc()).all()
    for col in columns:
        loc = url_for('frontend.column_detail', slug=col.slug, _external=True)
        # 模块8：伪静态开启时使用伪静态链接（可选）
        if Setting.get('seo_rewrite_enable') == 'on':
            root = request.url_root.rstrip('/')
            loc = f'{root}/{col.slug}.html'
        urls.append({
            'loc': loc,
            'lastmod': _lastmod(col.updated_at),
            'changefreq': cfg_col_cf,
            'priority': cfg_col_pri,
        })

    # 文章页
    articles = Article.query.filter(
        Article.site_id == current_site_id(),
        Article.status == STATUS_PUBLISHED,
        Article.is_deleted == False,
    ).order_by(Article.published_at.desc()).all()
    for a in articles:
        if Setting.get('seo_rewrite_enable') == 'on':
            root = request.url_root.rstrip('/')
            loc = f'{root}/article-{a.id}.html'
        else:
            loc = url_for('frontend.article_detail', slug=a.column.slug,
                          aid=a.id, _external=True)
        urls.append({
            'loc': loc,
            'lastmod': _lastmod(a.updated_at or a.published_at),
            'changefreq': cfg_art_cf,
            'priority': cfg_art_pri,
        })

    # v2.2.0：聚合启用插件贡献的 URL（轮播图无详情页、产品详情页等）
    try:
        from ..plugin_system import collect_sitemap_urls
        urls.extend(collect_sitemap_urls(site_id=current_site_id()))
    except Exception as e:
        # 插件隔离：插件 URL 收集失败时仅生成本站内置页面
        current_app.logger.warning('收集插件 Sitemap URL 失败，已跳过：%s', e)

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        parts.append('  <url>')
        parts.append(f'    <loc>{escape(u["loc"])}</loc>')
        if u['lastmod']:
            parts.append(f'    <lastmod>{u["lastmod"]}</lastmod>')
        parts.append(f'    <changefreq>{u["changefreq"]}</changefreq>')
        parts.append(f'    <priority>{u["priority"]}</priority>')
        parts.append('  </url>')
    parts.append('</urlset>')
    parts.append('')

    return current_app.response_class(
        '\n'.join(parts), mimetype='application/xml'
    )


# v2.6.0：404/500 错误处理已迁移至 app/errors.py 统一注册
# （支持 403 + 三协议分发：前台主题 / 后台模板 / API JSON）


def _health_detail_visible():
    """v3.3.6 安全：``/healthz?detail=1`` 的全量详情只对可信调用方开放。

    历史版本对匿名请求直接回显 ``cms_version``、``db_dialect``、缓存/限流/
    调度器的实现与站点 ID。这些是选型指纹：拿到「3.3.0 + sqlite + memory
    限流」就能去 CHANGELOG 里对准那个版本已知的漏洞，连扫版本号都省了。

    判定顺序：后台登录态 → 运维 token → 配置显式放开。
    """
    from flask_login import current_user

    if getattr(current_user, 'is_authenticated', False):
        return True
    if current_app.config.get('ZHYCMS_HEALTH_DETAIL_PUBLIC'):
        return True
    expected = current_app.config.get('ZHYCMS_HEALTH_TOKEN') or ''
    if not expected:
        return False
    supplied = request.headers.get('X-Health-Token') or request.args.get('token') or ''
    return bool(supplied) and hmac.compare_digest(supplied, expected)


# v2.4.0：Docker 健康检查端点（豁免初始化拦截）
@frontend_bp.route('/healthz')
def healthz():
    from sqlalchemy import text

    detail = str(request.args.get('detail') or '').lower() in ('1', 'true', 'yes')
    db_ok = True
    try:
        db.session.execute(text('SELECT 1'))
    except Exception as e:
        db_ok = False
        current_app.logger.warning('健康检查数据库探测失败：%s', e)

    if not detail:
        # 保持轻量：默认只探测数据库，语义与旧版本一致
        if db_ok:
            return '{"status":"ok"}', 200, {'Content-Type': 'application/json'}
        return '{"status":"error"}', 503, {'Content-Type': 'application/json'}

    if not _health_detail_visible():
        # 只回状态：足够做探活与告警，不构成版本/栈指纹
        payload = {
            'status': 'ok' if db_ok else 'error',
            'database': 'ok' if db_ok else 'error',
            'detail': 'restricted',
        }
        import json
        return json.dumps(payload, ensure_ascii=False), (200 if db_ok else 503), {
            'Content-Type': 'application/json'}

    from ..services.runtime_guard import check_runtime
    from ..sites import current_site, current_site_id, SESSION_KEY

    runtime = current_app.config.get('ZHYCMS_RUNTIME_INFO') or check_runtime(current_app)
    redis_state = 'disabled'
    redis_conn = current_app.config.get('JWT_BLOCKLIST_REDIS')
    redis_flavor = current_app.config.get('ZHYCMS_REDIS_FLAVOR')
    if redis_conn is not None:
        try:
            redis_conn.ping()
            redis_state = 'ok'
            # v3.3.0：启动时未识别到后端类型时，此处按需补识别
            if not redis_flavor:
                from ..services.redis_backend import describe as _describe_redis
                redis_flavor = _describe_redis(redis_conn)['flavor']
        except Exception as e:
            redis_state = 'error'
            current_app.logger.warning('健康检查 Redis 探测失败：%s', e)
    redis_flavor = redis_flavor or 'disabled'

    sid = current_site_id()
    site = current_site()
    if sid == 0:
        resolved_by = 'default'
    elif session.get(SESSION_KEY) == sid:
        resolved_by = 'session'
    else:
        resolved_by = 'domain'

    payload = {
        'status': 'ok' if db_ok else 'error',
        'cms_version': Setting.CMS_VERSION,
        'database': 'ok' if db_ok else 'error',
        'db_dialect': (current_app.config.get('ZHYCMS_DB_DIALECT')
                       or db.engine.dialect.name),
        'redis': redis_state,
        'redis_flavor': redis_flavor,
        'cache': runtime.get('cache_backend', 'unknown'),
        'limiter': runtime.get('limiter_backend', 'unknown'),
        'scheduler': runtime.get('scheduler', 'unknown'),
        'workers': runtime.get('workers', 1),
        'site': {
            'id': sid,
            'status': getattr(site, 'status', None),
            'resolved_by': resolved_by,
        },
    }
    import json
    return json.dumps(payload, ensure_ascii=False), (200 if db_ok else 503), {
        'Content-Type': 'application/json'}
