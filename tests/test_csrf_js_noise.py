"""csrf.js 静态指纹降噪（v3.3.6）。

所有站点的 csrf.js 逐字节一致时，SHA-256 可作为 ZhyCMS 的识别指纹。动态路由
在脚本尾部追加随机注释，使每次响应散列不同，同时不改变脚本语义。
"""
from __future__ import annotations

import hashlib
import re
from typing import Any


def _get(client: Any) -> Any:
    resp = client.get('/static/js/csrf.js')
    assert resp.status_code == 200
    return resp


def test_each_response_has_distinct_sha256(client):
    """同一客户端连续两次请求，响应散列必须不同。"""
    a = hashlib.sha256(_get(client).get_data()).hexdigest()
    b = hashlib.sha256(_get(client).get_data()).hexdigest()
    assert a != b


def test_noise_is_trailing_js_comment_only(client):
    """去掉尾部噪点注释后，内容必须与磁盘脚本逐字节一致。"""
    body = _get(client).get_data(as_text=True)
    stripped = re.sub(r'\n/\* [0-9a-f]{64} \*/\n$', '', body)
    assert stripped != body, '响应应携带 64 位十六进制噪点注释'
    with open('app/static/js/csrf.js', encoding='utf-8') as f:
        assert stripped == f.read()


def test_script_semantics_preserved(client):
    body = _get(client).get_data(as_text=True)
    # 关键功能点不能被噪点破坏
    assert 'window' in body and 'csrfToken' in body
    assert "meta[name=\"csrf-token\"]" in body
    assert body.rstrip().endswith('*/')


def test_response_headers_disable_cache(client):
    resp = _get(client)
    assert resp.mimetype == 'application/javascript'
    assert 'no-store' in resp.headers.get('Cache-Control', '')


def test_static_file_fingerprint_no_longer_stable(client):
    """与磁盘原文件的散列不同：指纹不再等于公开常量。"""
    with open('app/static/js/csrf.js', 'rb') as f:
        origin = hashlib.sha256(f.read()).hexdigest()
    noisy = hashlib.sha256(_get(client).get_data()).hexdigest()
    assert noisy != origin
