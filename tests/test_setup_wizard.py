"""v3.3.5 初始化向导测试：步骤守卫、连接测试、国密落盘、安装幂等。"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Any

import pytest

import app.admin.setup as setup_mod


@pytest.fixture
def wizard(
    app: Any, monkeypatch: Any, tmp_path: Any,
) -> Iterator[dict[str, Any]]:
    """隔离向导状态文件、安装标记与加密配置文件，并模拟未初始化。"""
    monkeypatch.setattr(setup_mod, '_INSTANCE_DIR', str(tmp_path))
    monkeypatch.setattr(setup_mod, '_STATE_PATH', str(tmp_path / '.setup_state.json'))
    monkeypatch.setattr(setup_mod, '_INSTALLED_MARKER', str(tmp_path / '.installed'))
    monkeypatch.setattr(setup_mod, '_is_initialized', lambda: False)
    crypto_file = tmp_path / 'crypto_profile.json'
    monkeypatch.setenv('ZHYCMS_CRYPTO_PROFILE_FILE', str(crypto_file))

    # 国密依赖可能未安装：对向导校验而言只关心“选择已接受并落盘”
    class _AvailableProvider:
        def is_available(self) -> bool:
            return True

    monkeypatch.setattr(setup_mod, 'get_provider', lambda *a, **k: _AvailableProvider())

    # 避免真实建库/写设置/建管理员/生成演示数据
    executed: list[str] = []
    monkeypatch.setattr(setup_mod, '_phase_database',
                        lambda state: executed.append('database') or 'sqlite')
    monkeypatch.setattr(setup_mod, '_phase_settings',
                        lambda state: executed.append('settings') or 'settings')
    monkeypatch.setattr(setup_mod, '_phase_demo',
                        lambda state: executed.append('demo') or 'demo')
    created: dict[str, Any] = {}

    def fake_create_admin(
        username: str, password: str, nickname: str | None = None,
    ) -> Any:
        created.update({'username': username, 'password': password, 'nickname': nickname})
        executed.append('admin')
        return object()

    monkeypatch.setattr(setup_mod, 'create_admin', fake_create_admin)

    yield {'module': setup_mod, 'executed': executed, 'created': created,
           'crypto_file': crypto_file, 'tmp_path': tmp_path}

    # 清空加密 profile 进程缓存，避免污染其他用例
    from app.utils.crypto import profile as profile_mod
    profile_mod._cache.update({'path': None, 'mtime': None, 'profile': None})


def _complete_to_step3(client: Any) -> None:
    assert client.post('/setup/step/1').status_code == 302
    r = client.post('/setup/step/2', data={'db_type': 'sqlite'})
    assert r.status_code == 302 and '/setup/step/3' in r.headers['Location']


def _security_form(**over: Any) -> dict[str, Any]:
    data = {
        'username': 'admin2',
        'nickname': '管理员',
        'password': 'Admin@12345xyz',
        'password_confirm': 'Admin@12345xyz',
        'crypto_profile': 'intl',
    }
    data.update(over)
    return data


def test_index_redirects_to_first_step(wizard, client):
    r = client.get('/setup')
    assert r.status_code == 302
    assert '/setup/step/1' in r.headers['Location']


def test_step_guard_blocks_jump_ahead(wizard, client):
    r = client.get('/setup/step/3')
    assert r.status_code == 302
    assert '/setup/step/1' in r.headers['Location']


def test_test_connection_sqlite_ok(wizard, client):
    r = client.post('/setup/test-connection', data={'db_type': 'sqlite'})
    assert r.status_code == 200
    assert r.get_json()['ok'] is True


def test_test_connection_missing_fields(wizard, client):
    r = client.post('/setup/test-connection', data={'db_type': 'mysql'})
    body = r.get_json()
    assert body['ok'] is False
    assert '主机' in body['message']


def test_step3_rejects_weak_password(wizard, client):
    _complete_to_step3(client)
    r = client.post('/setup/step/3', data=_security_form(password='short', password_confirm='short'))
    assert r.status_code == 200
    assert '密码' in r.get_data(as_text=True)


def test_full_install_writes_gm_profile_and_clears_state(wizard, client):
    _complete_to_step3(client)
    r = client.post('/setup/step/3', data=_security_form(crypto_profile='gm'))
    assert r.status_code == 302 and '/setup/step/4' in r.headers['Location']

    r = client.post('/setup/install', data={'demo_type': 'none'})
    assert r.status_code == 302 and '/setup/done' in r.headers['Location']

    # 加密算法落盘为 gm
    data = json.loads(wizard['crypto_file'].read_text(encoding='utf-8'))
    assert data['profile'] == 'gm'

    # 密码按向导输入传递，阶段顺序：加密 → 数据库 → 设置 → 管理员 → 演示
    assert wizard['created']['username'] == 'admin2'
    assert wizard['created']['password'] == 'Admin@12345xyz'
    assert wizard['executed'] == ['database', 'settings', 'admin', 'demo']

    # 安装标记写入，状态文件在 done 页后清理
    assert os.path.exists(wizard['tmp_path'] / '.installed')
    assert client.get('/setup/done').status_code == 200
    assert not os.path.exists(wizard['tmp_path'] / '.setup_state.json')


def test_duplicate_install_is_idempotent(wizard, client):
    _complete_to_step3(client)
    client.post('/setup/step/3', data=_security_form(crypto_profile='intl'))
    client.post('/setup/install', data={'demo_type': 'none'})

    first_count = len(wizard['executed'])
    r = client.post('/setup/install', data={'demo_type': 'none'})
    assert r.status_code == 302 and '/setup/done' in r.headers['Location']
    assert len(wizard['executed']) == first_count  # 未重复执行安装阶段
