"""SECRET_KEY 强度校验（v3.3.7）。"""
from __future__ import annotations

import os

import pytest
from flask import Flask

from app.config import TESTING_SECRET_KEY_FALLBACK
from app.core import secret_strength as ss

STRONG_32 = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'


def _make_app(secret_key: str | None) -> Flask:
    app = Flask(__name__)
    app.config['SECRET_KEY'] = secret_key
    return app


class TestAssessSecretKey:
    def test_empty_rejected(self):
        for value in ('', '   ', None):
            ok, reason = ss.assess_secret_key(value)
            assert ok is False
            assert reason

    def test_length_boundary(self):
        assert ss.assess_secret_key('a1b2c3d4e5f60718293a4b5c6d7e8f9')[0] is False  # 31 位
        assert ss.assess_secret_key(STRONG_32)[0] is True  # 32 位

    @pytest.mark.parametrize('value', [
        'changeme', 'changeme-please-use-env', TESTING_SECRET_KEY_FALLBACK,
        'your-secret-0123456789abcdef0123456789ab',
        'ci-only-secret-key-0123456789abcdef0123456789',
        'password0123456789abcdef012345678',
        'zhycms-secret-0123456789abcdef0123456789a',
    ])
    def test_weak_tokens_rejected(self, value):
        ok, reason = ss.assess_secret_key(value)
        assert ok is False
        assert reason
        if len(value) >= ss.MIN_LENGTH:
            assert '弱密钥' in reason

    def test_low_entropy_rejected(self):
        ok, reason = ss.assess_secret_key('a' * 32)
        assert ok is False
        assert '重复度' in reason

    def test_distinct_chars_boundary(self):
        assert ss.assess_secret_key('abcdefg12' * 4)[0] is False  # 9 种字符
        assert ss.assess_secret_key('abcdefgh12' * 4)[0] is True  # 10 种字符


class TestEnforceSecretKey:
    def test_testing_env_exempt(self):
        app = _make_app('changeme')
        ss.enforce_secret_key(app, 'testing')  # 不抛异常
        assert app.config['SECRET_KEY'] == 'changeme'

    def test_env_weak_key_refused_in_production(self):
        app = _make_app('changeme')
        with pytest.raises(SystemExit) as exc:
            ss.enforce_secret_key(app, 'production', source='env')
        message = str(exc.value)
        assert 'SECRET_KEY 强度校验未通过' in message
        assert 'token_hex(32)' in message

    def test_env_weak_key_refused_in_development(self):
        app = _make_app('short-key')
        with pytest.raises(SystemExit):
            ss.enforce_secret_key(app, 'development', source='env')

    def test_strong_key_passes(self):
        app = _make_app(STRONG_32)
        ss.enforce_secret_key(app, 'production', source='env')
        assert app.config['SECRET_KEY'] == STRONG_32

    def test_weak_file_key_regenerated(self, monkeypatch, tmp_path):
        monkeypatch.setattr('app.config.BASE_DIR', str(tmp_path))
        (tmp_path / 'instance').mkdir()
        (tmp_path / 'instance' / 'secret_key').write_text('changeme', encoding='utf-8')

        app = _make_app('changeme')
        ss.enforce_secret_key(app, 'production', source='file')

        new_key = app.config['SECRET_KEY']
        assert new_key != 'changeme'
        assert len(new_key) == 64
        assert ss.assess_secret_key(new_key)[0] is True
        assert (tmp_path / 'instance' / 'secret_key').read_text(encoding='utf-8') == new_key
        assert oct(os.stat(tmp_path / 'instance' / 'secret_key').st_mode)[-3:] == '600'

    def test_regenerate_failure_refused(self, monkeypatch, tmp_path):
        monkeypatch.setattr('app.config.BASE_DIR', str(tmp_path))
        app = _make_app('changeme')

        monkeypatch.setattr(ss, '_regenerate_file_key', lambda: None)
        with pytest.raises(SystemExit):
            ss.enforce_secret_key(app, 'production', source='file')

    def test_regenerate_reuses_existing_strong_key(self, monkeypatch, tmp_path):
        """多 worker 并发启动时，后启动的进程应复用已落盘的强密钥。"""
        monkeypatch.setattr('app.config.BASE_DIR', str(tmp_path))
        (tmp_path / 'instance').mkdir()
        (tmp_path / 'instance' / 'secret_key').write_text(STRONG_32, encoding='utf-8')

        assert ss._regenerate_file_key() == STRONG_32


class TestSecretKeySource:
    def test_env_takes_priority(self, monkeypatch):
        monkeypatch.setenv('ZHYCMS_SECRET_KEY', STRONG_32)
        assert ss.secret_key_source() == 'env'

    def test_file_source(self, monkeypatch, tmp_path):
        monkeypatch.delenv('ZHYCMS_SECRET_KEY', raising=False)
        monkeypatch.delenv('ZHOCMS_SECRET_KEY', raising=False)
        monkeypatch.setattr('app.config.BASE_DIR', str(tmp_path))
        (tmp_path / 'instance').mkdir()
        (tmp_path / 'instance' / 'secret_key').write_text(STRONG_32, encoding='utf-8')
        assert ss.secret_key_source() == 'file'

    def test_generated_source_without_file(self, monkeypatch, tmp_path):
        monkeypatch.delenv('ZHYCMS_SECRET_KEY', raising=False)
        monkeypatch.delenv('ZHOCMS_SECRET_KEY', raising=False)
        monkeypatch.setattr('app.config.BASE_DIR', str(tmp_path))
        assert ss.secret_key_source() == 'generated'
