"""Content-Security-Policy 响应头构建。"""
import logging

logger = logging.getLogger('app')


# v3.1.8 F-001：CSP 指令 → Setting 白名单键映射（值为换行分隔的 origin 列表）。
# 注意：frame-ancestors 不开放白名单（防点击劫持基线不可松动）；
# SVG 响应的 sandbox CSP 为安全兜底，永远不读取白名单。
_CSP_EXTRA_SOURCES = (
    ('script-src', 'security_csp_script_src'),
    ('style-src', 'security_csp_style_src'),
    ('img-src', 'security_csp_img_src'),
    ('font-src', 'security_csp_font_src'),
    ('connect-src', 'security_csp_connect_src'),
    ('media-src', 'security_csp_media_src'),
    ('frame-src', 'security_csp_frame_src'),
)

# 指令输出顺序：与 v3.1.7 基线逐字节一致，追加指令插在 frame-ancestors 之前
_CSP_DIRECTIVE_ORDER = (
    'default-src', 'script-src', 'style-src', 'img-src', 'font-src',
    'connect-src', 'media-src', 'frame-src', 'frame-ancestors',
)


def _build_csp() -> str:
    """构建 Content-Security-Policy 头（v3.1.8 F-001）。

    基础策略与 v3.1.7 完全一致；再从 Setting 读取 7 个指令的第三方源白名单
    （换行分隔 origin，保存时已校验格式）追加到对应指令。空白名单时输出与
    v3.1.7 基线逐字节一致（回归基线）。Setting 有请求级整表缓存，逐请求
    构建无额外 SQL；DB 不可用时降级为纯基础策略。
    """
    directives = {
        'default-src': ["'self'"],
        'script-src': ["'self'", "'unsafe-inline'"],
        'style-src': ["'self'", "'unsafe-inline'"],
        'img-src': ["'self'", 'data:', 'https:'],
        'font-src': ["'self'", 'data:'],
        'frame-ancestors': ["'self'"],
    }
    try:
        from ..models.setting import Setting
        for directive, key in _CSP_EXTRA_SOURCES:
            raw = Setting.get(key) or ''
            extra = [line.strip() for line in raw.splitlines() if line.strip()]
            if extra:
                directives.setdefault(directive, []).extend(extra)
    except Exception as e:
        # DB 不可用（初始化向导等阶段）：降级为纯基础策略
        logger.warning('CSP 白名单读取失败，使用基础策略：%s', e)
    parts = []
    for name in _CSP_DIRECTIVE_ORDER:
        sources = directives.get(name)
        if sources:
            parts.append(name + ' ' + ' '.join(sources))
    return '; '.join(parts)
