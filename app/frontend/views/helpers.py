"""前台视图 · helpers（v3.3.6 自 app/frontend/views.py 拆出）。"""
from __future__ import annotations

import hmac
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from functools import wraps
from typing import Any
from urllib.parse import urlencode

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, session, current_app, jsonify, send_from_directory
)
from werkzeug.wrappers import Response

from ...extensions import db
from ...models.column import Column, ColumnField
from ...models.article import Article, ArticleFieldValue
from ...models.fragment import Fragment
# 自定义表单 v2.3.0 起转为内置插件 plugins/form，前台 /form/<slug> 路由由插件蓝本提供
from ...models.setting import Setting
from ...models.workflow import STATUS_PUBLISHED
from ...utils.themes import (
    theme_template, get_column_template, get_active_theme,
    THEMES_DIR, THEME_SLUG_RE,
)
from ...utils.captcha import generate_captcha
from ...utils.helpers import safe_int
from ...sites import current_site_id, current_site
from .. import frontend_bp


_VIEW_FLUSH_THRESHOLD = 200

_VIEW_PENDING_TTL = 86400

_HOME_SECTION_LIMITS = {
    'products': 8, 'services': 6, 'news': 6, 'cases': 4,
    'courses': 8, 'teachers': 6, 'campus-news': 6,
    'dishes': 8, 'food-news': 6,
}


def frontend_pager_url(column: Column, page: Any) -> str:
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


def _cache_enabled() -> bool:
    return Setting.get('cache_enable') == 'on'


def _frontend_authenticated() -> bool:
    """当前访客是否为已登录的前台用户（由启用的插件守卫提供，无守卫恒 False）。"""
    try:
        from ...plugin_system import frontend_guard
        guard = frontend_guard()
        return bool(guard and guard['is_authenticated']())
    except Exception as e:
        # 插件隔离：前台登录守卫不可用时按未登录处理
        current_app.logger.warning('读取前台登录守卫失败：%s', e)
        return False


def _member_only_redirect(column: Column) -> Response | None:
    """member_only 栏目对未登录前台访客返回登录跳转 Response，否则 None。"""
    if not getattr(column, 'member_only', False):
        return None
    try:
        from ...plugin_system import frontend_guard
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


def _try_cache(
    key: str,
    ttl_setting_key: str,
    default_ttl: int = 600,
    view_arg: str | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """页面缓存装饰器（简易）：根据 Setting.cache_enable 开关决定是否走缓存。

    v3.1.3 M8（GitCode issue #3）：view_arg 指定视图参数中的文章 id 形参名。
    整页缓存命中时视图函数体不会执行，原实现导致浏览量在缓存窗口内不增长；
    命中路径改为显式调用 _incr_view 累加（缓存页本身不含实时计数，
    增量由调度器/阈值合并回 DB）。
    """
    from ...extensions import cache

    def decorator(view_func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view_func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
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
                from ...i18n import select_locale
                cache_key += '|loc=' + select_locale()
            except Exception as e:
                current_app.logger.warning('前台缓存键附加语言失败：%s', e)
            # v2.6.3：缓存键包含当前主题，主题切换后新旧主题绝不串页
            # （多 worker / 缓存清理失败时的纵深防御，正常切换仍由后台主动 cache.clear）
            try:
                cache_key += '|theme=' + get_active_theme()
            except Exception as e:
                current_app.logger.warning('前台缓存键附加主题失败：%s', e)
            # v3.4.0：缓存键包含前端栈，避免 legacy / modern 页面互相串用
            try:
                from ...utils.themes import resolve_ui_stack
                cache_key += '|ui=' + resolve_ui_stack()
            except Exception as e:
                current_app.logger.warning('前台缓存键附加前端栈失败：%s', e)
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


def _view_pending_key(site_id: int | None = None) -> str:
    from ...sites import current_site_id
    sid = current_site_id() if site_id is None else site_id
    return f'article:viewed:pending:site{sid}'


def _incr_view(aid: int) -> None:
    """浏览量计数：优先缓存累加（消除每详情请求一次写事务）；
    缓存不可用时回落旧行为直接递增 DB。"""
    from ...extensions import cache
    from ...sites import current_site_id

    sid = current_site_id()
    key = _view_pending_key(sid)
    try:
        pending: Any = cache.get(key)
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


def _flush_site_views(site_id: int) -> None:
    """把指定站点的浏览量增量合并回 DB。"""
    from ...extensions import cache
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


def _flush_view_counts() -> None:
    """把所有站点的浏览量增量合并回 DB（APScheduler 周期任务 / 阈值触发）。

    先取后删之间存在微小竞态窗口：窗口内到达的增量可能随删除丢失，
    对浏览量这类近似统计可接受（与 issue 方案 A「临时键+过期合并」一致）；
    合并失败时增量放回缓存，避免丢数。

    v3.2.10：多 worker 下用缓存锁保证同一轮只由一方合并，避免重复回写。
    """
    from ...extensions import cache
    from ...models.site import Site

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
        # 经包属性调用：测试以 monkeypatch 替换 app.frontend.views._flush_site_views
        from app.frontend import views as _pkg
        for sid in site_ids or [0]:
            _pkg._flush_site_views(sid)
    finally:
        try:
            cache.delete(lock_key)
        except Exception as e:
            current_app.logger.warning('浏览量合并锁释放失败：%s', e)


def _inject_default_alt(html: str) -> str:
    """模块8：把 HTML 中 <img ... alt="" 或缺失 alt> 的 alt 补充为 Setting 默认值。"""
    if not html:
        return html
    default_alt = Setting.get('seo_image_alt_default') or ''
    if not default_alt:
        return html
    default_alt = default_alt.replace('"', '&quot;')

    def _rep(match: re.Match[str]) -> str:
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


def _build_nav() -> list[dict[str, Any]]:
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
        from ...plugin_system import plugin_frontend_menus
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


def _seo_text(*values: Any) -> str:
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


def _seo(
    column: Column | None = None, article: Article | None = None
) -> dict[str, str]:
    """获取页面 SEO 信息（v2.5.0：按当前 locale 取翻译，无翻译回退主表字段）。

    v3.2.1 站群：基线为「站点 SEO 优先，空值回退全局设置」；
    文章/栏目自身 SEO 仍优先于站点基线。
    v3.3.6：三个字段固定返回字符串，空值一律为 ``''``，不再透出 ``None``。
    """
    from ...utils.i18n_content import t_field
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




__all__ = ['frontend_pager_url', '_cache_enabled', '_frontend_authenticated', '_member_only_redirect', '_try_cache', '_view_pending_key', '_incr_view', '_flush_site_views', '_flush_view_counts', '_inject_default_alt', '_build_nav', '_seo_text', '_seo', '_VIEW_FLUSH_THRESHOLD', '_VIEW_PENDING_TTL', '_HOME_SECTION_LIMITS']
