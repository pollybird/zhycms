"""v3.3.5：国密 Provider（SM4 / SM3 / PBKDF2）测试。"""
from __future__ import annotations

from typing import Any

import pytest

from app.utils import crypto
from app.utils.crypto import digests, keys, profile as profile_mod

TEST_KEY = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='


@pytest.fixture(autouse=True)
def _gm_env(monkeypatch: Any) -> None:
    monkeypatch.setattr(crypto, '_resolve_key', lambda: TEST_KEY)
    monkeypatch.setattr(crypto, 'get_profile', lambda: 'gm')
    monkeypatch.setattr(crypto, '_warned_unavailable', False)


def test_sm3_known_vector():
    assert digests.sm3_hex(b'abc') == (
        '66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0')


def test_gm_roundtrip_and_prefix():
    token = crypto.encrypt_value('国密敏感值')
    assert token.startswith('gm1:')
    assert crypto.decrypt_value(token) == '国密敏感值'


def test_fernet_token_readable_under_gm():
    fernet_token = crypto._get_fernet(TEST_KEY).encrypt(b'legacy').decode()
    assert crypto.decrypt_value(fernet_token) == 'legacy'


def test_gm_tamper_detected():
    token = crypto.encrypt_value('tamper')
    replacement = 'AA' if token[-2:] != 'AA' else 'BB'
    tampered = token[:-2] + replacement
    assert crypto.decrypt_value(tampered) == ''


def test_kdf_deterministic_and_label_isolated():
    assert len(keys.sm4_key(TEST_KEY)) == 16
    assert len(keys.mac_key(TEST_KEY)) == 32
    assert keys.sm4_key(TEST_KEY) == keys.sm4_key(TEST_KEY)
    assert keys.sm4_key(TEST_KEY) != keys.sm4_key(TEST_KEY + 'x')


def test_gm_password_hash_and_legacy_verify():
    stored = crypto.hash_password('Admin123456!')
    assert stored.startswith('pbkdf2_sm3$')
    assert crypto.verify_password(stored, 'Admin123456!')
    assert not crypto.verify_password(stored, 'wrong')
    assert crypto.needs_rehash(stored) is False

    from werkzeug.security import generate_password_hash
    legacy = generate_password_hash('Admin123456!')
    assert crypto.verify_password(legacy, 'Admin123456!')
    assert crypto.needs_rehash(legacy) is True


def test_profile_file_roundtrip(monkeypatch, tmp_path):
    path = tmp_path / 'crypto_profile.json'
    monkeypatch.setenv('ZHYCMS_CRYPTO_PROFILE_FILE', str(path))
    monkeypatch.delenv('ZHYCMS_CRYPTO_PROFILE', raising=False)
    assert profile_mod.get_profile() == 'intl'
    assert profile_mod.set_profile('gm') == 'gm'
    assert path.exists()
    assert profile_mod.get_profile() == 'gm'


def test_profile_env_override(monkeypatch, tmp_path):
    path = tmp_path / 'crypto_profile.json'
    monkeypatch.setenv('ZHYCMS_CRYPTO_PROFILE_FILE', str(path))
    profile_mod.set_profile('intl')
    monkeypatch.setenv('ZHYCMS_CRYPTO_PROFILE', 'gm')
    assert profile_mod.get_profile() == 'gm'


def test_gm_jwt_roundtrip(app, monkeypatch):
    from app.utils import api_jwt

    with app.app_context():
        monkeypatch.setattr(api_jwt, 'jwt_secret', lambda: 'site-secret')
        monkeypatch.setattr(api_jwt, 'access_expires_seconds', lambda: 300)
        token = api_jwt.create_token(7)
        assert api_jwt._token_algorithm(token) == 'HS-SM3'
        claims = api_jwt.decode_token(token, expected_type='access')
        assert claims['sub'] == '7'

        import jwt as pyjwt
        with pytest.raises(pyjwt.InvalidSignatureError):
            api_jwt.decode_token(token[:-2] + 'AA')


def test_gm_jwt_expired_rejected(app, monkeypatch):
    from app.utils import api_jwt

    with app.app_context():
        monkeypatch.setattr(api_jwt, 'jwt_secret', lambda: 'site-secret')
        monkeypatch.setattr(api_jwt, 'access_expires_seconds', lambda: -10)
        token = api_jwt.create_token(7)
        import jwt as pyjwt
        with pytest.raises(pyjwt.ExpiredSignatureError):
            api_jwt.decode_token(token)
