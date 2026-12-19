"""v3.3.6 安全：匿名请求不得暴露 CMS 版本与栈指纹。

覆盖两个入口：

- ``GET /healthz?detail=1``：历史版本对匿名请求回显 ``cms_version``、
  ``db_dialect``、缓存/限流/调度器实现与站点 ID；
- ``GET /api/v1/openapi.json``：``info.version`` 直接取 ``Setting.CMS_VERSION``。

修复后：前者只对后台登录态 / ``X-Health-Token`` / 显式配置放开；
后者的 ``info.version`` 换成与发布节奏解耦的契约版本。
"""
from __future__ import annotations

import json
from typing import Any

import pytest

from app.models.setting import Setting


def _detail(
    client: Any, url: str = '/healthz?detail=1',
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    resp = client.get(url, headers=headers or {})
    return resp.status_code, json.loads(resp.get_data(as_text=True))


def test_anonymous_detail_hides_version(client):
    status, data = _detail(client)

    assert status == 200
    assert data['status'] == 'ok'
    assert 'cms_version' not in data
    assert 'cms_version' not in json.dumps(data)
    assert Setting.CMS_VERSION not in json.dumps(data)


def test_anonymous_detail_hides_stack_fingerprint(client):
    _, data = _detail(client)

    for key in ('db_dialect', 'cache', 'limiter', 'scheduler', 'workers', 'redis_flavor', 'site'):
        assert key not in data, f'匿名详情不应包含 {key}'
    assert data.get('detail') == 'restricted'


def test_plain_healthz_unchanged(client):
    resp = client.get('/healthz')

    assert resp.status_code == 200
    assert json.loads(resp.get_data(as_text=True)) == {'status': 'ok'}


def test_token_unlocks_full_detail(app, client):
    app.config['ZHYCMS_HEALTH_TOKEN'] = 'ops-token-1234'
    try:
        status, data = _detail(client, headers={'X-Health-Token': 'ops-token-1234'})

        assert status == 200
        assert data['cms_version'] == Setting.CMS_VERSION
        assert 'db_dialect' in data

        # 错误的 token 仍按匿名处理
        _, denied = _detail(client, headers={'X-Health-Token': 'wrong-token'})
        assert 'cms_version' not in denied
    finally:
        app.config['ZHYCMS_HEALTH_TOKEN'] = ''


def test_token_absent_by_default(app, client):
    """未配置 token 时不存在隐式放行通道。"""
    assert app.config.get('ZHYCMS_HEALTH_TOKEN') in ('', None)

    _, data = _detail(client, '/healthz?detail=1&token=')
    assert 'cms_version' not in data


def test_admin_session_unlocks_full_detail(admin_client):
    status, data = _detail(admin_client)

    assert status == 200
    assert data['cms_version'] == Setting.CMS_VERSION
    assert 'db_dialect' in data


def test_public_detail_switch(app, client):
    """显式放开时行为回到旧版，供内网自建场景使用。"""
    app.config['ZHYCMS_HEALTH_DETAIL_PUBLIC'] = True
    try:
        _, data = _detail(client)
        assert data['cms_version'] == Setting.CMS_VERSION
    finally:
        app.config['ZHYCMS_HEALTH_DETAIL_PUBLIC'] = False


def test_openapi_version_is_contract_version(app, client):
    from app.api.openapi import API_SPEC_VERSION

    resp = client.get('/api/v1/openapi.json')
    assert resp.status_code == 200

    spec = json.loads(resp.get_data(as_text=True))
    assert spec['info']['version'] == API_SPEC_VERSION
    assert spec['info']['version'] != Setting.CMS_VERSION
    assert spec['openapi'] == '3.0.3'


@pytest.mark.parametrize('secret_path', ['/healthz?detail=1', '/api/v1/openapi.json'])
def test_no_release_version_in_body(client, secret_path):
    """两个入口的响应体里都不应出现当前发布号。"""
    body = client.get(secret_path).get_data(as_text=True)

    assert Setting.CMS_VERSION not in body