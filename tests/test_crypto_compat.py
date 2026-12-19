"""v3.3.5：国际算法（intl）密文与签名兼容性测试。"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import pytest

from app.utils import crypto

TEST_KEY = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='
# v3.3.4 由 Fernet 生成的固定密文（密钥同上），确保存量数据可解
LEGACY_TOKEN = (
    'gAAAAABrC4cr7hoxz8g-WbPSr0vfmJP7Uh26Lm9NVP9geydThz78D9XK8ry-fDWsGvQCm-F1vF8Gm0w'
    'K8jCD4or44YBGqjGbtg=='
)


@pytest.fixture(autouse=True)
def _intl_env(monkeypatch: Any) -> None:
    monkeypatch.delenv('ZHYCMS_CRYPTO_PROFILE', raising=False)
    monkeypatch.setattr(crypto, '_resolve_key', lambda: TEST_KEY)
    monkeypatch.setattr(crypto, 'get_profile', lambda: 'intl')
    monkeypatch.setattr(crypto, '_warned_unavailable', False)


def test_legacy_fernet_fixture_decrypts():
    assert crypto.decrypt_value(LEGACY_TOKEN) == 'legacy-secret'


def test_encrypt_keeps_fernet_format_and_roundtrip():
    token = crypto.encrypt_value('sensitive')
    assert token.startswith('gAAAAA')
    assert crypto.decrypt_value(token) == 'sensitive'


def test_plaintext_passthrough_and_is_encrypted():
    assert crypto.decrypt_value('plain-text') == 'plain-text'
    assert crypto.is_encrypted(LEGACY_TOKEN)
    assert crypto.is_encrypted('gm1:abc')
    assert not crypto.is_encrypted('plain')


def test_intl_webhook_signature_bytes_unchanged():
    msg = b'1710000000.' + b'{"a":1}'
    expected = hmac.new(b'secret', msg, hashlib.sha256).hexdigest()
    assert crypto.hmac_hex('secret', msg) == expected


def test_intl_password_uses_werkzeug_scrypt():
    stored = crypto.hash_password('Admin123456!')
    assert stored.startswith('scrypt:')
    assert crypto.verify_password(stored, 'Admin123456!')
    assert not crypto.verify_password(stored, 'wrong')
    assert crypto.needs_rehash(stored) is False


def test_intl_jwt_stays_hs256(app, monkeypatch):
    from app.utils import api_jwt

    with app.app_context():
        monkeypatch.setattr(api_jwt, 'jwt_secret', lambda: 'site-secret')
        monkeypatch.setattr(api_jwt, 'access_expires_seconds', lambda: 300)
        token = api_jwt.create_token(7)
        assert api_jwt._token_algorithm(token) == 'HS256'
        claims = api_jwt.decode_token(token, expected_type='access')
        assert claims['sub'] == '7'
