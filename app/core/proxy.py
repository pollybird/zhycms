"""反向代理请求头解析（v3.4.1）。

项目自带的 nginx 站点模板会转发 ``X-Real-IP`` / ``X-Forwarded-For`` /
``X-Forwarded-Proto``（见 ``app/services/site_deploy.py``），但 Flask 默认
不读取这些头，导致代理后所有访客共享代理 IP：限流阈值被全站共摊、
审计与登录日志记录代理地址、sitemap/robots 生成 ``http://`` 绝对地址。

可信层数按「后台安全设置 > 环境变量 ZHYCMS_TRUSTED_PROXY_COUNT > 0」解析，
0 表示直连部署、不信任任何转发头（防止客户端伪造 IP 绕过限流）。后台设置
优先，是为了让没有技术人员的老站点升级后不用改环境变量也能在管理界面完成
配置；解析结果做 5 秒进程内缓存，避免每个请求都查一次 settings 表。
"""
from __future__ import annotations

import time
from typing import Any, Callable, cast

# 设置项 key（后台「安全设置 → 访问来源识别」写入，全局键）
SETTING_KEY = 'trusted_proxy_count'
# 允许的最大可信层数：正常部署 1–3 层，留出余量即可，避免误填超大值
MAX_TRUSTED_PROXY_COUNT = 10
# 进程内缓存秒数：后台改完立即 reset，其余场景最多 5 秒生效
CACHE_TTL_SECONDS = 5.0

_CACHE_NAME = 'zhycms_proxy_count'


def _parse_count(raw: Any) -> int:
    """把设置值/环境变量解析为 0–MAX 的整数；无法解析返回 0。"""
    try:
        value = int(str(raw).strip() or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(MAX_TRUSTED_PROXY_COUNT, value))


def _env_count(app: Any) -> int:
    return _parse_count(app.config.get('ZHYCMS_TRUSTED_PROXY_COUNT') or 0)


def _setting_count(app: Any) -> int | None:
    """读取后台设置；未配置（空）返回 None，表示回退环境变量。"""
    from ..models.setting import Setting
    with app.app_context():
        raw = (Setting.get(SETTING_KEY, '') or '').strip()
    if not raw:
        return None
    return _parse_count(raw)


def resolve_trusted_proxy_count(app: Any, use_cache: bool = True) -> int:
    """解析当前生效的可信代理层数：后台设置优先，其次环境变量，默认 0。"""
    cache = app.extensions.get(_CACHE_NAME)
    now = time.monotonic()
    if use_cache and cache and now - cache['ts'] < CACHE_TTL_SECONDS:
        return int(cache['count'])
    try:
        count = _setting_count(app)
    except Exception as exc:  # 数据库未初始化（首次安装 / 迁移未执行）
        app.logger.debug('读取反向代理层数设置失败，回退环境变量：%s', exc)
        count = None
    effective = _env_count(app) if count is None else count
    app.extensions[_CACHE_NAME] = {'ts': now, 'count': effective}
    return effective


def reset_proxy_cache(app: Any) -> None:
    """后台保存设置后立即失效缓存，使新值在下一次请求生效。"""
    app.extensions.pop(_CACHE_NAME, None)


class TrustedProxyMiddleware:
    """按当前生效层数动态应用 ``ProxyFix`` 的 WSGI 中间件。

    层数为 0 时不做任何 environ 改写（零成本直通），因此直连部署即使收到
    伪造的 ``X-Forwarded-*`` 也不会影响限流键、审计日志与绝对 URL。
    """

    def __init__(self, wsgi_app: Callable[..., Any],
                 resolve: Callable[[], int]) -> None:
        self._app = wsgi_app
        self._resolve = resolve

    def __call__(self, environ: dict[str, Any],
                 start_response: Callable[..., Any]) -> Any:
        count = self._resolve()
        if count <= 0:
            return self._app(environ, start_response)
        from werkzeug.middleware.proxy_fix import ProxyFix
        proxy_fix = ProxyFix(self._app, x_for=count, x_proto=count,
                             x_host=count, x_port=count)
        return proxy_fix(environ, start_response)


def apply_proxy_fix(app: Any) -> bool:
    """安装动态中间件（始终安装，实际是否生效由层数决定）。"""
    app.wsgi_app = TrustedProxyMiddleware(
        app.wsgi_app, lambda: resolve_trusted_proxy_count(app))
    return True


def proxy_diagnostics() -> dict[str, Any]:
    """后台安全设置页的「访问来源检测」，帮助非技术管理员判断该填几层。

    只做只读展示：当前请求带了哪些转发头、应用当前识别到的 IP/协议，
    以及按检测结果给出的建议值。
    """
    from flask import current_app, request
    app = cast(Any, current_app)._get_current_object()
    forwarded_for = request.headers.get('X-Forwarded-For', '')
    forwarded_proto = request.headers.get('X-Forwarded-Proto', '')
    real_ip = request.headers.get('X-Real-IP', '')
    effective = resolve_trusted_proxy_count(app)
    has_forwarded = bool(forwarded_for or real_ip)
    suggestion = ''
    if effective == 0 and has_forwarded:
        suggestion = (
            '检测到前置代理已转发客户端地址，但当前未启用解析：限流与日志会把'
            '代理地址当成访客地址。单层 nginx 请填写 1；若代理链有多级，按实际'
            '跳数填写。'
        )
    elif effective > 0 and not has_forwarded:
        suggestion = (
            '已启用解析但当前请求没有转发头：若您是直接访问服务器（未经代理），'
            '这一项对您无影响；确认所有入口都经过代理后再保留该值。'
        )
    return {
        'count': effective,
        'env_count': _env_count(app),
        'forwarded_for': forwarded_for,
        'forwarded_proto': forwarded_proto,
        'real_ip': real_ip,
        'remote_addr': request.remote_addr or '',
        'scheme': request.scheme,
        'host': request.host,
        'suggestion': suggestion,
    }
