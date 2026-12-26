"""后台短信验证插件测试（admin_sms_2fa）。

覆盖：
- 未绑定 + 跳过策略：保持原有登录行为；
- 未绑定 + 禁止登录策略：登录被拒绝；
- 已绑定：密码通过后跳转验证码页，未验证前不建立后台登录态；
- 验证码错误 / 正确 / 失败超限 / 重发频控；
- 后台设置页与手机号绑定保存；
- 插件未启用时路由 404。
"""
from __future__ import annotations

from typing import Any, Iterator

import pytest

PLUGIN = 'admin_sms_2fa'
PHONE = '13800000000'
ADMIN_PASSWORD = 'admin123'


def _csrf(client: Any) -> str:
    with client.session_transaction() as sess:
        return sess.get('_csrf_token') or ''


def _login(client: Any, captcha: str = 'abcd') -> Any:
    with client.session_transaction() as sess:
        sess['captcha'] = captcha
    return client.post('/admin/login', data={
        'username': 'admin', 'password': ADMIN_PASSWORD, 'captcha': captcha,
    })


def _bind(app: Any, phone: str = PHONE) -> int:
    """给超管绑定手机号，返回 user_id。"""
    from app.extensions import db
    from app.models.user import User
    from plugins.admin_sms_2fa.models import AdminSms2FABinding
    with app.app_context():
        admin = User.query.filter_by(username='admin', is_deleted=False).first()
        AdminSms2FABinding.query.filter_by(user_id=admin.id).delete()
        db.session.add(AdminSms2FABinding(user_id=admin.id, phone=phone))
        db.session.commit()
        return int(admin.id)


@pytest.fixture
def twofa(app: Any, monkeypatch: Any) -> Iterator[dict[str, Any]]:
    """启用插件并捕获下发的验证码（不真实发送短信）。"""
    from app.extensions import db
    from app.models.setting import Setting
    from app.plugin_system import disable_plugin, enable_plugin
    import plugins.admin_sms_2fa.sms as sms_mod
    from plugins.admin_sms_2fa.models import AdminSms2FABinding, AdminSms2FACode

    captured: list[str] = []
    monkeypatch.setattr(sms_mod, '_send', lambda phone, code: captured.append(code))

    with app.app_context():
        assert enable_plugin(PLUGIN) is None
        AdminSms2FABinding.query.delete()
        AdminSms2FACode.query.delete()
        Setting.set('admin_sms_2fa_unbound_policy', 'skip')
        Setting.set('admin_sms_2fa_send_interval', '30')
        db.session.commit()
    yield {'captured': captured}
    with app.app_context():
        disable_plugin(PLUGIN)
        AdminSms2FABinding.query.delete()
        AdminSms2FACode.query.delete()
        db.session.commit()


class TestLoginChallenge:

    def test_unbound_skip_keeps_normal_login(self, app, client, twofa):
        resp = _login(client)
        assert resp.status_code == 302
        assert 'sms-2fa' not in resp.headers['Location']
        with client.session_transaction() as sess:
            assert sess.get('_user_id')

    def test_unbound_deny_blocks_login(self, app, client, twofa):
        from app.extensions import db
        from app.models.setting import Setting
        with app.app_context():
            Setting.set('admin_sms_2fa_unbound_policy', 'deny')
            db.session.commit()
        resp = _login(client)
        assert resp.status_code == 302
        assert 'login' in resp.headers['Location']
        with client.session_transaction() as sess:
            assert not sess.get('_user_id')

    def test_bound_login_requires_sms_code(self, app, client, twofa):
        _bind(app)
        resp = _login(client)
        assert resp.status_code == 302
        assert 'sms-2fa/verify' in resp.headers['Location']
        with client.session_transaction() as sess:
            assert not sess.get('_user_id')
            assert sess.get('admin_sms_2fa_pending')
        assert len(twofa['captured']) == 1

        page = client.get('/admin/sms-2fa/verify')
        assert page.status_code == 200
        html = page.get_data(as_text=True)
        assert '138****0000' in html

    def test_wrong_then_correct_code_logs_in(self, app, client, twofa):
        _bind(app)
        _login(client)
        code = twofa['captured'][-1]
        page = client.get('/admin/sms-2fa/verify')
        token = _csrf(client)
        bad = client.post('/admin/sms-2fa/verify', data={'code': '000000'},
                          headers={'X-CSRF-Token': token})
        assert bad.status_code == 302
        assert 'sms-2fa/verify' in bad.headers['Location']
        with client.session_transaction() as sess:
            assert not sess.get('_user_id')

        good = client.post('/admin/sms-2fa/verify', data={'code': code},
                           headers={'X-CSRF-Token': token})
        assert good.status_code == 302
        assert 'sms-2fa' not in good.headers['Location']
        with client.session_transaction() as sess:
            assert sess.get('_user_id')
            assert not sess.get('admin_sms_2fa_pending')
        assert page.status_code == 200

    def test_too_many_wrong_codes_forces_relogin(self, app, client, twofa):
        from app.extensions import db
        from app.models.setting import Setting
        with app.app_context():
            Setting.set('admin_sms_2fa_max_attempts', '3')
            db.session.commit()
        _bind(app)
        _login(client)
        client.get('/admin/sms-2fa/verify')
        token = _csrf(client)
        locations = []
        for _ in range(3):
            resp = client.post('/admin/sms-2fa/verify', data={'code': '000000'},
                               headers={'X-CSRF-Token': token})
            locations.append(resp.headers['Location'])
        assert 'login' in locations[-1]
        with client.session_transaction() as sess:
            assert not sess.get('admin_sms_2fa_pending')
            assert not sess.get('_user_id')

    def test_resend_is_rate_limited(self, app, client, twofa):
        _bind(app)
        _login(client)
        client.get('/admin/sms-2fa/verify')
        token = _csrf(client)
        before = len(twofa['captured'])
        resp = client.post('/admin/sms-2fa/resend', headers={'X-CSRF-Token': token})
        assert resp.status_code == 302
        assert len(twofa['captured']) == before  # 30 秒间隔内不重复下发

    def test_verify_without_pending_redirects_login(self, app, client, twofa):
        resp = client.get('/admin/sms-2fa/verify')
        assert resp.status_code == 302
        assert 'login' in resp.headers['Location']


class TestAdminSettings:

    def test_settings_page_renders(self, app, admin_client, twofa):
        resp = admin_client.get('/admin/sms-2fa')
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert '短信通道' in html
        assert '管理员手机号绑定' in html

    def test_bindings_saved(self, app, admin_client, twofa):
        from app.models.user import User
        from plugins.admin_sms_2fa.models import AdminSms2FABinding
        with app.app_context():
            uid = User.query.filter_by(username='admin', is_deleted=False).first().id
        resp = admin_client.post('/admin/sms-2fa', data={
            'action': 'bindings', f'phone_{uid}': PHONE,
        })
        assert resp.status_code == 302
        with app.app_context():
            binding = AdminSms2FABinding.query.filter_by(user_id=uid).first()
            assert binding is not None and binding.phone == PHONE

    def test_settings_saved(self, app, admin_client, twofa):
        from app.models.setting import Setting
        resp = admin_client.post('/admin/sms-2fa', data={
            'action': 'settings',
            'admin_sms_2fa_provider': 'log',
            'admin_sms_2fa_code_ttl': '600',
            'admin_sms_2fa_send_interval': '90',
            'admin_sms_2fa_unbound_policy': 'deny',
        })
        assert resp.status_code == 302
        with app.app_context():
            assert Setting.get('admin_sms_2fa_code_ttl') == '600'
            assert Setting.get('admin_sms_2fa_send_interval') == '90'
            assert Setting.get('admin_sms_2fa_unbound_policy') == 'deny'

    def test_routes_404_when_plugin_disabled(self, app, admin_client):
        from app.plugin_system import disable_plugin
        with app.app_context():
            disable_plugin(PLUGIN)
        assert admin_client.get('/admin/sms-2fa').status_code == 404
