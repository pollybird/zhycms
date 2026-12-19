"""v3.3.5：加密调用点回归测试。"""
from __future__ import annotations

from typing import Any

import pytest
from werkzeug.security import generate_password_hash

from app.utils import crypto
from app.utils.crypto import digests

TEST_KEY = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='


def _use_gm(monkeypatch: Any) -> None:
    monkeypatch.setattr(crypto, '_resolve_key', lambda: TEST_KEY)
    monkeypatch.setattr(crypto, 'get_profile', lambda: 'gm')
    monkeypatch.setattr(crypto, '_warned_unavailable', False)


def test_setting_sensitive_gm_roundtrip(app, monkeypatch):
    from app.extensions import db
    from app.models.setting import Setting

    _use_gm(monkeypatch)
    with app.app_context():
        Setting.set('oss_access_secret', 'top-secret')
        db.session.commit()
        row = Setting.query.filter_by(key='oss_access_secret', site_id=0).first()
        assert row.value.startswith('gm1:')
        db.session.expire_all()
        assert Setting.get('oss_access_secret') == 'top-secret'

        Setting.set('oss_access_secret', '')
        db.session.commit()


def test_webhook_sign_uses_sm3_under_gm(monkeypatch):
    from app.services.webhook import sign

    _use_gm(monkeypatch)
    expected = digests.hmac_sm3_hex('secret', b'1710000000.{"a":1}')
    assert sign('secret', 1710000000, '{"a":1}') == expected


def test_user_password_rehash_under_gm(monkeypatch):
    from app.models.user import User

    _use_gm(monkeypatch)
    user = User(username='rehash-user', password_hash=generate_password_hash('pw-123456'))
    assert user.check_password('pw-123456')
    assert user.password_hash.startswith('pbkdf2_sm3$')
    assert not user.check_password('wrong')


def test_member_sms_hash_switches_with_profile(app, monkeypatch):
    from plugins.member.models import MemberSmsCode

    _use_gm(monkeypatch)
    with app.app_context():
        secret = app.config.get('ZHYCMS_ENC_KEY') or app.config.get('SECRET_KEY')
        expected = digests.hmac_sm3_hex(secret, '13800000000:123456')
        assert MemberSmsCode.hash_code('13800000000', '123456') == expected
        # 升级前的旧哈希仍保留，供 verify_code 兼容校验
        assert MemberSmsCode.legacy_hash_code('13800000000', '123456') != expected
