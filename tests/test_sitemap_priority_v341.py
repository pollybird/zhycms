"""v3.4.1：sitemap 文章页优先级回归测试。

历史缺陷：``Setting.DEFAULTS['seo_sitemap_priority_article']`` 被写成 ``'6.0'``，
而 sitemap 协议的 ``<priority>`` 取值范围是 0.0–1.0，输出 6.0 会被搜索引擎
忽略或告警。这里同时守住「默认值」与「实际输出」两层。
"""
from __future__ import annotations

import re
from typing import Any

import pytest

pytestmark = pytest.mark.security

_PRIORITY_RE = re.compile(r'<priority>([^<]+)</priority>')


def test_default_article_priority_is_legal() -> None:
    from app.models.setting import Setting
    assert Setting.DEFAULTS['seo_sitemap_priority_article'] == '0.6'


def test_stored_priority_within_protocol_range(app: Any) -> None:
    """默认库（bootstrap 已写入默认设置）里的文章优先级必须落在 0.0–1.0。"""
    from app.models.setting import Setting
    with app.app_context():
        value = Setting.get('seo_sitemap_priority_article') or '0.6'
    assert 0.0 <= float(value) <= 1.0


def test_sitemap_outputs_only_legal_priorities(app: Any) -> None:
    resp = app.test_client().get('/sitemap.xml')
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert '6.0' not in body
    priorities = _PRIORITY_RE.findall(body)
    assert priorities, 'sitemap.xml 至少应包含首页条目'
    for value in priorities:
        assert 0.0 <= float(value) <= 1.0, f'非法 priority: {value}'


_SEO_ADVANCED_KEYS = (
    'seo_sitemap_priority_column', 'seo_sitemap_priority_article',
    'seo_sitemap_changefreq_column', 'seo_sitemap_changefreq_article',
    'seo_rewrite_enable', 'cache_enable',
    'cache_ttl_index', 'cache_ttl_column', 'cache_ttl_article',
    'seo_robots_custom', 'seo_image_alt_default',
)


def test_admin_rejects_out_of_range_priority(app: Any, admin_client: Any) -> None:
    """后台 POST 非法优先级（如 6.0）不落库；合法值正常保存。"""
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        # 记录原始行（含 site_id），结束后整体还原，避免污染其他用例
        snapshot = {
            (row.key, row.site_id): row.value
            for row in Setting.query.filter(Setting.key.in_(_SEO_ADVANCED_KEYS)).all()
        }
    try:
        resp = admin_client.post('/admin/settings/seo-advanced',
                                 data={'seo_sitemap_priority_article': '6.0'})
        assert resp.status_code in (302, 303)
        with app.app_context():
            stored = Setting.query.filter_by(
                key='seo_sitemap_priority_article').first()
            assert stored is None or stored.value != '6.0'

        admin_client.post('/admin/settings/seo-advanced',
                          data={'seo_sitemap_priority_article': '0.7'})
        with app.app_context():
            assert Setting.get('seo_sitemap_priority_article') == '0.7'
    finally:
        with app.app_context():
            Setting.query.filter(Setting.key.in_(_SEO_ADVANCED_KEYS)).delete(
                synchronize_session=False)
            for (key, site_id), value in snapshot.items():
                db.session.add(Setting(key=key, site_id=site_id, value=value,
                                       description=key))
            db.session.commit()
