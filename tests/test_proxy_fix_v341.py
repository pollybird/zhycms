"""v3.4.1 反向代理头解析（可信层数）回归测试。

覆盖三类行为：
- 默认（0 层）不信任 ``X-Forwarded-*``，直连部署无法被伪造头污染；
- 层数解析优先级：后台全局设置 > 环境变量 ``ZHYCMS_TRUSTED_PROXY_COUNT`` > 0，
  且 0–10 截断、非法值按 0 处理；
- 后台「安全设置 → 访问来源识别」可读写该配置（老站点升级无需改环境变量）。
"""
from __future__ import annotations

import os
from typing import Any

import pytest
from flask import Flask, jsonify, request

from app.config import _resolve_trusted_proxy_count
from app.core.proxy import (
    MAX_TRUSTED_PROXY_COUNT,
    TrustedProxyMiddleware,
    apply_proxy_fix,
    reset_proxy_cache,
    resolve_trusted_proxy_count,
)

pytestmark = pytest.mark.security

_FORWARDED = {
    'X-Forwarded-For': '203.0.113.9',
    'X-Forwarded-Proto': 'https',
    'X-Forwarded-Host': 'demo.example.com',
}

# 后台安全设置页整表提交，测试里改了这些键必须在结束时还原，避免污染其他用例
_SECURITY_KEYS = (
    'trusted_proxy_count', 'login_max_fail', 'login_lock_minutes',
    'login_abnormal_city_alert', 'password_min_length',
    'password_require_upper', 'password_require_lower',
    'password_require_digit', 'password_require_special',
)


def _make_app(env_count: int) -> Flask:
    app = Flask(__name__)
    app.secret_key = 'test'
    app.config['ZHYCMS_TRUSTED_PROXY_COUNT'] = env_count

    @app.route('/whoami')
    def whoami() -> Any:
        return jsonify({
            'remote_addr': request.remote_addr,
            'scheme': request.scheme,
            'url_root': request.url_root,
        })

    apply_proxy_fix(app)
    return app


def _snapshot_security(app: Any) -> dict[str, str]:
    from app.models.setting import Setting
    with app.app_context():
        return {key: Setting.get(key, '') or '' for key in _SECURITY_KEYS}


def _restore_security(app: Any, snapshot: dict[str, str]) -> None:
    from app.models.setting import Setting
    from app.extensions import db
    with app.app_context():
        for key, value in snapshot.items():
            Setting.set(key, value)
        db.session.commit()
    reset_proxy_cache(app)


def _set_setting(app: Any, key: str, value: str) -> None:
    """写入设置并提交（Setting.set 本身不 commit，新 app context 才能读到）。"""
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        Setting.set(key, value)
        db.session.commit()


def test_default_ignores_forwarded_headers() -> None:
    """未配置可信代理时，转发头一律不生效（限流键不会被伪造 IP 改写）。"""
    app = _make_app(0)
    with app.test_client() as client:
        payload = client.get('/whoami', headers=_FORWARDED).get_json()
    assert payload == {
        'remote_addr': '127.0.0.1',
        'scheme': 'http',
        'url_root': 'http://localhost/',
    }


def test_single_proxy_uses_forwarded_ip_and_scheme() -> None:
    app = _make_app(1)
    with app.test_client() as client:
        payload = client.get('/whoami', headers=_FORWARDED).get_json()
    assert payload['remote_addr'] == '203.0.113.9'
    assert payload['scheme'] == 'https'
    # sitemap.xml / robots.txt 的绝对地址来自 request.url_root
    assert payload['url_root'] == 'https://demo.example.com/'


def test_multi_hop_takes_value_by_trusted_count() -> None:
    """两层代理时取倒数第二个地址（右侧 count 个为可信代理追加）。"""
    app = _make_app(2)
    headers = {
        'X-Forwarded-For': '198.51.100.7, 203.0.113.9',
        'X-Forwarded-Proto': 'https',
    }
    with app.test_client() as client:
        payload = client.get('/whoami', headers=headers).get_json()
    assert payload['remote_addr'] == '198.51.100.7'


def test_middleware_resolves_count_per_request() -> None:
    """层数由解析函数按请求读取，切换后无需重启进程。"""
    app = Flask(__name__)
    app.secret_key = 'test'
    inner = app.wsgi_app

    @app.route('/whoami')
    def whoami() -> Any:
        return jsonify({'remote_addr': request.remote_addr})

    app.wsgi_app = TrustedProxyMiddleware(inner, lambda: 1)
    with app.test_client() as client:
        assert client.get('/whoami', headers=_FORWARDED).get_json() == {
            'remote_addr': '203.0.113.9'}
    app.wsgi_app = TrustedProxyMiddleware(inner, lambda: 0)
    with app.test_client() as client:
        assert client.get('/whoami', headers=_FORWARDED).get_json() == {
            'remote_addr': '127.0.0.1'}


def test_apply_proxy_fix_always_installs_middleware() -> None:
    """中间件常驻，是否生效由层数决定（0 时零成本直通）。"""
    assert apply_proxy_fix(_make_app(0)) is True
    assert apply_proxy_fix(_make_app(1)) is True


def test_invalid_env_falls_back_to_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ZHYCMS_TRUSTED_PROXY_COUNT', 'not-a-number')
    assert _resolve_trusted_proxy_count() == 0


def test_env_count_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ZHYCMS_TRUSTED_PROXY_COUNT', '3')
    assert _resolve_trusted_proxy_count() == 3
    monkeypatch.setenv('ZHYCMS_TRUSTED_PROXY_COUNT', '-1')
    assert _resolve_trusted_proxy_count() == 0


def test_default_config_has_zero_trusted_proxy(app: Any) -> None:
    """默认配置必须为 0，避免升级后无条件信任客户端可控的转发头。"""
    if 'ZHYCMS_TRUSTED_PROXY_COUNT' not in os.environ:
        assert app.config['ZHYCMS_TRUSTED_PROXY_COUNT'] == 0
    assert isinstance(app.config['ZHYCMS_TRUSTED_PROXY_COUNT'], int)


def test_setting_overrides_env(
    app: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """后台设置为权威来源，环境变量仅作回退（老站点升级无需改环境变量）。"""
    from app.models.setting import Setting
    snapshot = _snapshot_security(app)
    monkeypatch.setitem(app.config, 'ZHYCMS_TRUSTED_PROXY_COUNT', 3)
    try:
        _set_setting(app, 'trusted_proxy_count', '2')
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == 2
        # 后台留空 → 回退环境变量
        _set_setting(app, 'trusted_proxy_count', '')
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == 3
    finally:
        _restore_security(app, snapshot)


def test_setting_value_is_clamped_and_invalid_safe(
    app: Any,
) -> None:
    from app.models.setting import Setting
    snapshot = _snapshot_security(app)
    try:
        _set_setting(app, 'trusted_proxy_count', '99')
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == MAX_TRUSTED_PROXY_COUNT
        _set_setting(app, 'trusted_proxy_count', 'abc')
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == 0
    finally:
        _restore_security(app, snapshot)


def test_reset_cache_makes_change_effective_immediately(app: Any) -> None:
    from app.models.setting import Setting
    snapshot = _snapshot_security(app)
    try:
        _set_setting(app, 'trusted_proxy_count', '0')
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == 0
        _set_setting(app, 'trusted_proxy_count', '1')
        # 未 reset 时命中 5 秒缓存
        assert resolve_trusted_proxy_count(app) == 0
        reset_proxy_cache(app)
        assert resolve_trusted_proxy_count(app) == 1
    finally:
        _restore_security(app, snapshot)


def test_admin_security_page_saves_trusted_proxy_count(
    app: Any, admin_client: Any,
) -> None:
    """后台「安全设置」可保存层数，非法值被拒绝且不覆盖原值。"""
    from app.models.setting import Setting
    snapshot = _snapshot_security(app)
    try:
        page = admin_client.get('/admin/settings/security')
        assert page.status_code == 200
        assert 'name="trusted_proxy_count"' in page.get_data(as_text=True)

        resp = admin_client.post(
            '/admin/settings/security', data={'trusted_proxy_count': '1'})
        assert resp.status_code in (302, 303)
        with app.app_context():
            assert Setting.get('trusted_proxy_count') == '1'

        resp = admin_client.post(
            '/admin/settings/security', data={'trusted_proxy_count': '99'})
        assert resp.status_code in (302, 303)
        with app.app_context():
            assert Setting.get('trusted_proxy_count') == '1'

        # 留空 = 恢复不启用
        admin_client.post('/admin/settings/security',
                          data={'trusted_proxy_count': ''})
        with app.app_context():
            assert Setting.get('trusted_proxy_count') in ('', None)
    finally:
        _restore_security(app, snapshot)
