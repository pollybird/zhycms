"""SEO meta 不得渲染出字面量 "None"（v3.3.6）。

线上曾出现 ``<meta name="keywords" content="None">``：``seo`` 上下文带入了
Python ``None``，Jinja 原样输出。这里从两个层面钉住行为：

- 上下文层：``_seo()`` 三个字段固定为字符串，空值即 ``''``；
- 输出层：``jinja_env.finalize`` 把任意表达式的 ``None`` 归一为空串，
  自定义主题写 ``{{ seo.keywords or None }}`` 也不会再漏出 "None"。
"""
from __future__ import annotations

from typing import Any

from app.extensions import db
from app.models.setting import Setting


def _force_null_settings(app: Any, *keys: str) -> None:
    """把指定 setting 行的 value 置为 NULL，模拟旧数据/异常数据。"""
    with app.app_context():
        for key in keys:
            row = Setting.query.filter_by(key=key, site_id=0).first()
            if row is None:
                row = Setting(key=key, site_id=0, value=None)
                db.session.add(row)
            else:
                row.value = None
        db.session.commit()


def test_home_meta_blank_when_settings_null(client, app):
    """seo_keywords / seo_description 为 NULL 时输出空串而非 "None"。"""
    _force_null_settings(app, 'seo_keywords', 'seo_description')
    html = client.get('/').get_data(as_text=True)

    assert 'content="None"' not in html
    assert '<meta name="keywords" content="">' in html
    assert '<meta name="description" content="">' in html


def test_column_page_meta_blank(client, app):
    """栏目页同样不得出现 "None"（栏目自身 SEO 为空时回退基线）。"""
    from tests.factories import make_column

    _force_null_settings(app, 'seo_keywords', 'seo_description')
    with app.app_context():
        make_column(name='测试栏目', slug='seo-col')
        db.session.commit()

    resp = client.get('/column/seo-col')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'content="None"' not in html
    assert '<meta name="keywords" content="">' in html


def test_seo_context_is_always_str(client, app):
    """``_seo()`` 的返回值必须是 str，不能把 None 透给模板。"""
    from app.frontend.views import _seo

    with app.test_request_context('/'):
        seo = _seo()
    for field in ('title', 'keywords', 'description'):
        assert isinstance(seo[field], str), f'{field} 不是字符串: {seo[field]!r}'


def test_seo_text_normalizes_none_and_blank():
    """``_seo_text`` 对 None、空串、纯空白的处理一致。"""
    from app.frontend.views import _seo_text

    assert _seo_text(None, None) == ''
    assert _seo_text('', '   ') == ''
    assert _seo_text(None, '', '兜底文案') == '兜底文案'
    assert _seo_text(0) == '0'


def test_jinja_finalize_none_renders_empty(app):
    """模板表达式求值为 None 时渲染空串——覆盖 ``{{ x or None }}`` 这类写法。"""
    template = app.jinja_env.from_string('meta=[{{ x }}] None=[{{ x or None }}]')
    out = template.render(x=None)
    assert out == 'meta=[] None=[]'