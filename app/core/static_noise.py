"""v3.3.6 安全：静态资源指纹降噪。

``/static/js/csrf.js`` 在所有站点内容逐字节一致，SHA-256 相同，扫描器可据此
判定站点运行的是 ZhyCMS（与版本无关的稳定指纹）。这里用精确路由覆盖 Flask
默认的静态分发，在脚本尾部追加随机注释噪点并禁用缓存，使每次响应的散列都
不同；噪点仅为 JS 块注释，不改变脚本语义与执行结果。
"""
import os
import secrets

from flask import Flask, Response

_CSRF_JS_ENDPOINT = 'csrf_js_noise'
_source_cache: dict[str, str] = {}


def _load_source(static_folder: str) -> str:
    """读取磁盘脚本并缓存字节内容（进程内一次 IO）。"""
    cached = _source_cache.get(static_folder)
    if cached is None:
        path = os.path.join(static_folder, 'js', 'csrf.js')
        with open(path, encoding='utf-8') as f:
            cached = f.read()
        _source_cache[static_folder] = cached
    return cached


def register_static_fingerprint_noise(app: Flask) -> None:
    """注册带噪点的 csrf.js 路由（精确规则优先于 /static/<path:filename>）。"""

    @app.route('/static/js/csrf.js', endpoint=_CSRF_JS_ENDPOINT)
    def csrf_js_noise() -> Response:
        body = f"{_load_source(app.static_folder or '')}\n/* {secrets.token_hex(32)} */\n"
        return Response(body, mimetype='application/javascript', headers={
            # 每次回源才产生新散列；禁用 304/强缓存，避免退化为固定指纹
            'Cache-Control': 'no-store, must-revalidate',
            'Pragma': 'no-cache',
        })
