"""内容 API 核心端点（只读）：站点信息、栏目、文章。

约定（DESIGN-v2.2.0.md §五）：
  - 响应包：{"code":0,"message":"ok","data":...,"meta":...}
  - api_enable=off → 所有端点 404
  - 鉴权模式 api_auth_mode：
      token = 旧 X-API-Token 静态令牌
      jwt   = 仅 Bearer JWT
      both  = 优先 Bearer JWT，回退 X-API-Token（默认，平滑过渡）
  - /auth/login 免鉴权；/auth/refresh 由 jwt_required(refresh=True) 自处理
  - 接口缓存 api_cache_ttl 秒（0=不缓存）；CORS 由 api_cors_origins 控制
  - 只输出前台可见数据（启用/未删除/文章已发布），不输出敏感字段
"""
from __future__ import annotations

import hmac
from functools import wraps

from typing import Any, Callable, cast

import jwt as pyjwt
from flask import Flask, g, request, jsonify, current_app
from sqlalchemy.orm import selectinload

from ..extensions import db, limiter
from ..models.column import Column, ColumnField
from ..models.article import Article
from ..models.setting import Setting
from ..models.user import User
from ..models.workflow import STATUS_PUBLISHED
from ..utils.db_utils import escape_like, LIKE_ESCAPE
from . import api_bp
from .openapi import openapi_doc


# ============================================================
# 响应与缓存工具
# ============================================================

def api_ok(data: Any = None, meta: Any = None) -> Any:
    return jsonify({'code': 0, 'message': 'ok', 'data': data, 'meta': meta})


def api_err(code: int, message: str, http: int | None = None) -> Any:
    status = {401: 401, 403: 403, 404: 404, 409: 409}.get(code, 400)
    return jsonify({'code': code, 'message': message, 'data': None, 'meta': None}), http or status


def api_cache(key_prefix: str) -> Callable[[Any], Any]:
    """接口缓存装饰器：api_cache_ttl 秒（0=关闭），key 含全参数。"""
    from ..extensions import cache

    def decorator(view_func: Any) -> Any:
        @wraps(view_func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            ttl = _int_setting('api_cache_ttl', 60)
            if ttl <= 0 or request.method != 'GET':
                return view_func(*args, **kwargs)
            cache_key = f'api/{key_prefix}/' + '/'.join(
                [str(v) for v in args] + [f'{k}={v}' for k, v in sorted(kwargs.items())]
            ) + request.query_string.decode('utf-8', errors='ignore')
            # v2.5.0：缓存键包含当前 locale，多语言内容互不串扰
            try:
                from ..i18n import select_locale
                cache_key += '|loc=' + select_locale()
            except Exception as e:
                current_app.logger.warning('API 缓存键附加语言失败：%s', e)
            # v3.2.0 站群：缓存键包含当前站点，避免跨站内容串扰
            try:
                from ..sites import current_site_id
                cache_key += '|site=' + str(current_site_id())
            except Exception as e:
                current_app.logger.warning('API 缓存键附加站点失败：%s', e)
            try:
                cached = cache.get(cache_key)
                if cached is not None:
                    return cached
            except Exception as e:
                current_app.logger.warning('API 缓存读取失败：%s', e)
            resp = view_func(*args, **kwargs)
            try:
                cache.set(cache_key, resp, timeout=ttl)
            except Exception as e:
                current_app.logger.warning('API 缓存写入失败：%s', e)
            return resp
        return wrapper
    return decorator


def _int_setting(key: str, default: int) -> int:
    try:
        return int(Setting.get(key, default))
    except (TypeError, ValueError):
        return default


def _read_limit() -> str:
    """只读端点限流值（每 IP 每分钟），从 Setting 读取。"""
    return f"{Setting.get('api_rate_limit_read', '120')} per minute"


# 只读端点统一限流装饰器（v2.6.3）
api_read_limit = limiter.limit(_read_limit)


# ============================================================
# 全局门控（api_enable / api_auth_mode）与 CORS
# ============================================================

# 免鉴权端点（登录/登出；refresh 由 jwt_required 装饰器自处理）
_AUTH_PUBLIC_ENDPOINTS = frozenset({
    'api.api_login', 'api.api_logout', 'api.api_openapi',
})


@api_bp.before_request
def _api_gate() -> Any:
    if Setting.get('api_enable') == 'off':
        return api_err(404, '资源不存在')

    endpoint = request.endpoint or ''
    # 登录/登出端点免鉴权；refresh 端点由 @jwt_required(refresh=True) 自处理
    if endpoint in _AUTH_PUBLIC_ENDPOINTS or endpoint == 'api.api_refresh':
        return None

    # v3.2.11：写端点默认关闭，开启后仅接受 Bearer JWT
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        if Setting.get('api_write_enable') != 'on':
            return api_err(404, '资源不存在')
        if not request.headers.get('Authorization', '').lower().startswith('bearer '):
            return api_err(403, '写接口仅支持 Bearer JWT')
        return _check_jwt()

    auth_mode = (Setting.get('api_auth_mode') or 'both').lower()

    # ---- 模式 1：仅旧 Token ----
    if auth_mode == 'token':
        return _check_api_token()

    # ---- 模式 2：仅 JWT ----
    if auth_mode == 'jwt':
        return _check_jwt()

    # ---- 模式 3：双轨（默认）：优先 JWT，回退 Token ----
    # 有 Bearer token 时校验 JWT；否则尝试旧 X-API-Token
    has_bearer = request.headers.get('Authorization', '').lower().startswith('bearer ')
    if has_bearer:
        return _check_jwt()
    return _check_api_token()


def _check_api_token() -> Any:
    """旧静态令牌校验：X-API-Token，恒时比较。

    v3.1.1 安全修复（fail-closed）：未配置令牌时默认拒绝所有请求，
    避免默认安装（api_token 为空）导致内容 API 全匿名可读。
    """
    token = Setting.get('api_token') or ''
    provided = request.headers.get('X-API-Token', '')
    if not token:
        if not provided:
            return api_err(401, 'API 未配置访问令牌，请在后台「内容 API」中生成')
        return api_err(401, 'API Token 无效或缺失')
    if not provided or not hmac.compare_digest(token, provided):
        return api_err(401, 'API Token 无效或缺失')
    return None


def active_user_for_identity(identity: Any) -> User | None:
    """按令牌主体读取账号，并复核删除、禁用与锁定状态。"""
    try:
        uid = int(identity)
    except (TypeError, ValueError):
        return None
    user = db.session.get(User, uid)
    if user is None or user.is_deleted or not user.is_active_flag or user.is_locked:
        return None
    return user


def _check_jwt() -> Any:
    """JWT 校验：Authorization: Bearer <token>（按当前站点密钥）。"""
    from ..utils.api_jwt import decode_token
    header = request.headers.get('Authorization', '') or ''
    if not header.lower().startswith('bearer '):
        return api_err(401, 'JWT 无效或已过期')
    try:
        claims = decode_token(header[7:].strip(), expected_type='access')
    except pyjwt.PyJWTError:
        return api_err(401, 'JWT 无效或已过期')
    if active_user_for_identity(claims.get('sub')) is None:
        return api_err(401, '账号不可用或令牌已失效')
    g.api_identity = claims.get('sub')
    g.api_claims = claims
    return None


def _register_cors(app: Flask) -> None:
    """按 api_cors_origins 为 /api/v1/* 追加跨域响应头（app 级 after_request）。"""

    @app.after_request
    def _add_cors(resp: Any) -> Any:
        if not request.path.startswith('/api/v1/'):
            return resp
        origins = (Setting.get('api_cors_origins') or '').strip()
        if not origins:
            return resp
        allow = origins
        origin = request.headers.get('Origin', '')
        if origins != '*' and origin:
            whitelist = [o.strip() for o in origins.split(',') if o.strip()]
            if origin in whitelist:
                allow = origin
            else:
                return resp
        resp.headers['Access-Control-Allow-Origin'] = allow
        resp.headers['Access-Control-Allow-Headers'] = 'X-API-Token, Authorization, Content-Type'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        if request.method == 'OPTIONS':
            return current_app.response_class('', 204, resp.headers)
        return resp


# ============================================================
# 序列化
# ============================================================

def _abs_url(url: str | None) -> str:
    """相对路径转绝对 URL（图片等资源，便于小程序端直接使用）。"""
    if not url:
        return ''
    if url.startswith(('http://', 'https://')):
        return url
    root = request.url_root.rstrip('/')
    return f'{root}{url if url.startswith("/") else "/" + url}'


def _column_brief(col: Column, with_children: bool = False) -> dict[str, Any]:
    data = {
        'id': col.id, 'name': col.name, 'slug': col.slug, 'type': col.type,
        'summary': col.summary or '',
        'sort_order': col.sort_order,
        'url': _abs_url(f'/{col.slug}.html')
        if Setting.get('seo_rewrite_enable') == 'on'
        else f'/column/{col.slug}',
    }
    if with_children:
        data['children'] = [
            _column_brief(c, with_children=True)
            for c in col.children.filter_by(is_enabled=True, is_deleted=False,
                                            member_only=False)
            .order_by(Column.sort_order.desc())
        ]
    return data


def _column_fields(col: Column) -> list[dict[str, Any]]:
    """栏目自定义字段（前台可见）+ 当前值（单页栏目自身字段值）。"""
    fields = col.fields.filter_by(
        is_deleted=False, is_frontend_visible=True
    ).order_by(ColumnField.sort_order.desc()).all()
    result: list[dict[str, Any]] = []
    for f in fields:
        value = col.get_field_value(f.id) if hasattr(col, 'get_field_value') else ''
        item: dict[str, Any] = {
            'key': f.field_key, 'label': f.label, 'type': f.field_type,
            'value': value or '',
        }
        if f.field_type in ('image', 'file') and value:
            item['url'] = _abs_url(value)
        result.append(item)
    return result


def _article_summary(a: Article, column: Column | None = None) -> dict[str, Any]:
    col = column or cast(Column, a.column)
    if Setting.get('seo_rewrite_enable') == 'on':
        url = _abs_url(f'/article-{a.id}.html')
    else:
        from flask import url_for
        try:
            url = url_for('frontend.article_detail', slug=col.slug, aid=a.id,
                          _external=True)
        except Exception as e:
            current_app.logger.warning('生成文章绝对 URL 失败（%s#%s）：%s', col.slug, a.id, e)
            url = f'/column/{col.slug}/article/{a.id}'
    return {
        'id': a.id, 'title': a.title, 'summary': a.summary or '',
        'cover': _abs_url(a.cover or ''),
        'author': a.author or '', 'source': a.source or '',
        'published_at': a.published_at.strftime('%Y-%m-%d %H:%M:%S')
        if a.published_at else '',
        'viewed': a.viewed or 0, 'url': url,
        'column': {'id': col.id, 'name': col.name, 'slug': col.slug},
    }


def _article_detail(a: Article, column: Column | None = None) -> dict[str, Any]:
    col = column or cast(Column, a.column)
    data = _article_summary(a, col)
    data.update({
        'content': a.content or '',
        'seo': {
            'title': a.seo_title or a.title,
            'keywords': a.seo_keywords or '',
            'description': a.seo_description or a.summary or '',
        },
        'fields': [
            {'key': f.field_key, 'label': f.label, 'type': f.field_type,
             'value': a.get_field_value(f.id) or ''}
            for f in col.fields.filter_by(is_deleted=False, is_frontend_visible=True)
            .order_by(ColumnField.sort_order.desc()).all()
        ],
    })
    return data


def _article_query(column_id: int) -> Any:
    return Article.query.filter(
        Article.column_id == column_id,
        Article.is_deleted == False,  # noqa: E712
        Article.status == STATUS_PUBLISHED,
    ).order_by(Article.sort_order.desc(), Article.published_at.desc())


def _pagination_meta(pagination: Any) -> dict[str, Any]:
    return {
        'page': pagination.page, 'per_page': pagination.per_page,
        'total': pagination.total, 'total_pages': pagination.pages,
    }


def _get_enabled_column(slug: str) -> Column | None:
    from ..sites import current_site_id
    col = Column.query.filter_by(
        slug=slug, is_deleted=False, site_id=current_site_id()).first()
    if col is None or not col.is_enabled or col.type == 'link' or col.member_only:
        # 内容接口没有前台会员身份，会员专属栏目统一按不存在处理
        return None
    return col


# ============================================================
# 核心端点
# ============================================================

@api_bp.route('/site')
@api_read_limit
@api_cache('site')
@openapi_doc('站点信息', tags=['site'], auth='both')
def site_info() -> Any:
    from ..sites import current_site, current_site_id
    s = Setting.get_dict()
    site = current_site()
    root_columns = Column.query.filter_by(
        parent_id=None, is_enabled=True, is_deleted=False, member_only=False,
        site_id=current_site_id()
    ).order_by(Column.sort_order.desc()).all()
    return api_ok({
        'site_id': current_site_id(),
        'name': s.get('site_name', ''),
        'subtitle': s.get('site_subtitle', ''),
        'logo': _abs_url(s.get('site_logo', '')),
        'copyright': s.get('footer_copyright', ''),
        'seo': {
            # v3.2.1：站点 SEO 优先，空值回退全局设置
            'title': (site.seo_title if site is not None and site.seo_title
                      else s.get('seo_title', '')),
            'keywords': (site.seo_keywords if site is not None and site.seo_keywords
                         else s.get('seo_keywords', '')),
            'description': (site.seo_description if site is not None and site.seo_description
                            else s.get('seo_description', '')),
        },
        'seo_title': (site.seo_title if site is not None and site.seo_title else ''),
        'seo_keywords': (site.seo_keywords if site is not None and site.seo_keywords else ''),
        'seo_description': (site.seo_description if site is not None and site.seo_description else ''),
        'nav': [_column_brief(c, with_children=True) for c in root_columns],
    })


@api_bp.route('/columns')
@api_cache('columns')
@openapi_doc(
    '栏目列表', tags=['content'], auth='both',
    params=[{'name': 'tree', 'in': 'query', 'schema': {'type': 'string',
                                                       'enum': ['0', '1']}}],
)
def columns_index() -> Any:
    from ..sites import current_site_id
    sid = current_site_id()
    if request.args.get('tree') == '1':
        roots = Column.query.filter_by(
            parent_id=None, is_enabled=True, is_deleted=False, member_only=False,
            site_id=sid
        ).order_by(Column.sort_order.desc()).all()
        return api_ok([_column_brief(c, with_children=True) for c in roots])

    q = Column.query.filter(Column.is_enabled == True,  # noqa: E712
                            Column.is_deleted == False,  # noqa: E712
                            Column.member_only == False,  # noqa: E712
                            Column.site_id == sid)
    parent_id = request.args.get('parent_id')
    if parent_id is not None and parent_id != '':
        q = q.filter(Column.parent_id == parent_id)
    col_type = request.args.get('type')
    if col_type in ('page', 'list', 'link'):
        q = q.filter(Column.type == col_type)
    items = q.order_by(Column.sort_order.desc()).all()
    return api_ok([_column_brief(c) for c in items])


@api_bp.route('/columns/<slug>')
@api_read_limit
@api_cache('column')
@openapi_doc(
    '栏目详情', tags=['content'], auth='both',
    params=[{'name': 'slug', 'in': 'path', 'required': True,
             'schema': {'type': 'string'}}],
)
def column_detail(slug: str) -> Any:
    col = _get_enabled_column(slug)
    if col is None:
        return api_err(404, '栏目不存在')
    data = _column_brief(col)
    data['seo'] = {
        'title': col.seo_title or col.name,
        'keywords': col.seo_keywords or '',
        'description': col.seo_description or col.summary or '',
    }
    if col.type == 'page':
        data['page_content'] = col.page_content or ''
        data['fields'] = _column_fields(col)
    return api_ok(data)


@api_bp.route('/columns/<slug>/articles')
@api_cache('column_articles')
@openapi_doc(
    '栏目文章列表', tags=['content'], auth='both',
    params=[
        {'name': 'slug', 'in': 'path', 'required': True, 'schema': {'type': 'string'}},
        {'name': 'page', 'in': 'query', 'schema': {'type': 'integer'}},
        {'name': 'limit', 'in': 'query', 'schema': {'type': 'integer'}},
    ],
)
def column_articles(slug: str) -> Any:
    col = _get_enabled_column(slug)
    if col is None:
        return api_err(404, '栏目不存在')

    # 含子栏目文章
    col_ids = [col.id]
    for child in col.children.filter_by(is_enabled=True, is_deleted=False,
                                        member_only=False).all():
        col_ids.append(child.id)

    page = max(_to_int(request.args.get('page'), 1), 1)
    per_page = min(max(_to_int(request.args.get('per_page'), 10), 1), 50)
    q = _article_query(col.id)
    if len(col_ids) > 1:
        q = Article.query.filter(
            Article.column_id.in_(col_ids),
            Article.is_deleted == False,  # noqa: E712
            Article.status == STATUS_PUBLISHED,
        ).order_by(Article.sort_order.desc(), Article.published_at.desc())
    keyword = (request.args.get('keyword') or '').strip()
    if keyword:
        # v3.1.9 VULN-010：转义 LIKE 通配符
        q = q.filter(Article.title.like(
            f'%{escape_like(keyword)}%', escape=LIKE_ESCAPE))
    pagination = q.paginate(page=page, per_page=per_page, error_out=False)
    return api_ok(
        [_article_summary(a) for a in pagination.items],
        meta=_pagination_meta(pagination),
    )


@api_bp.route('/articles/<int:aid>')
@api_cache('article')
@openapi_doc(
    '文章详情', tags=['content'], auth='both',
    params=[{'name': 'aid', 'in': 'path', 'required': True,
             'schema': {'type': 'integer'}}],
)
def article_detail(aid: int) -> Any:
    from ..sites import current_site_id
    # v3.4.1：字段值改为按需加载，详情组装会逐字段取值，这里一次性批量取回
    a = db.session.get(Article, aid, options=[selectinload(cast(Any, Article.field_values))])
    if a is None or a.is_deleted or a.status != STATUS_PUBLISHED:
        return api_err(404, '文章不存在')
    if int(a.site_id or 0) != int(current_site_id()):
        return api_err(404, '文章不存在')
    col = cast(Column, a.column)
    if col is None or col.is_deleted or not col.is_enabled or col.member_only:
        return api_err(404, '文章不存在')

    data = _article_detail(a, col)
    prev_a = _article_query(col.id).filter(Article.id < a.id) \
        .order_by(Article.id.desc()).first()
    next_a = _article_query(col.id).filter(Article.id > a.id) \
        .order_by(Article.id.asc()).first()
    data['prev'] = {'id': prev_a.id, 'title': prev_a.title} if prev_a else None
    data['next'] = {'id': next_a.id, 'title': next_a.title} if next_a else None
    return api_ok(data)


def _to_int(val: Any, default: int) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


# ============================================================
# OpenAPI 契约（v3.2.11）
# ============================================================

@api_bp.route('/openapi.json')
@api_read_limit
@api_cache('openapi')
def api_openapi() -> Any:
    """输出 OpenAPI 3.0 契约（随 api_enable 开关生效，免鉴权）。"""
    from .openapi import build_spec
    return jsonify(build_spec(current_app))
