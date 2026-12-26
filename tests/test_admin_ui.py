"""后台 AdminLTE 4 骨架测试（v3.4.0 M1）。

覆盖：登录页与后台主框架只引用 modern 资产、后台骨架类名与侧栏开关、
错误页继承新骨架、业务模板可覆盖的块（page_header/breadcrumb/content）仍生效。
"""
from __future__ import annotations


def _html(resp) -> str:
    return resp.get_data(as_text=True)


def _assert_modern_assets(html: str) -> None:
    """后台页面统一加载 modern 资产，且不再引用 AdminLTE 3 / icheck。"""
    assert 'vendor/adminlte/4.10.5/' in html
    assert 'vendor/fontawesome/5.15.4/' in html
    assert 'vendor/adminlte/3.2.0/' not in html
    assert 'icheck-bootstrap' not in html
    assert 'vendor/jquery/3.6.4/' not in html


def test_login_page_uses_modern_assets_without_jquery(client) -> None:
    resp = client.get('/admin/login')
    assert resp.status_code == 200
    html = _html(resp)
    _assert_modern_assets(html)
    # 登录页不需要组件脚本，避免为一枚验证码加载整套 jQuery / Bootstrap
    assert 'vendor/jquery/4.1.0/' not in html
    assert 'vendor/adminlte/4.10.5/js/' not in html


def test_login_captcha_refresh_is_native(client) -> None:
    resp = client.get('/admin/login')
    html = _html(resp)
    assert 'id="captcha-img"' in html
    assert 'addEventListener' in html
    assert 'vendor/jquery' not in html
    assert '$(' not in html


def test_admin_layout_uses_adminlte4_structure(admin_client) -> None:
    resp = admin_client.get('/admin/')
    assert resp.status_code == 200
    html = _html(resp)
    _assert_modern_assets(html)
    # 组件脚本来自 Bootstrap 5 bundle（AdminLTE 4 的样式本身已含 Bootstrap 5 CSS）
    assert 'vendor/bootstrap/5.3.9/js/bootstrap.bundle.min.js' in html
    assert 'vendor/jquery/4.1.0/' in html
    # AdminLTE 4 骨架：app-wrapper / app-header / app-sidebar / app-main
    for cls in ('app-wrapper', 'app-header', 'app-sidebar', 'app-main', 'app-content'):
        assert cls in html
    # 侧栏开关与下拉使用 AdminLTE 4 / BS5 属性，不再依赖 BS4 的 data-widget/data-toggle
    assert 'data-lte-toggle="sidebar"' in html
    assert 'data-bs-toggle="dropdown"' in html
    assert 'data-widget="pushmenu"' not in html
    # 兼容桥 CSS 只在 body.zhycms-modern 作用域生效，骨架必须带该标记
    assert 'zhycms-modern' in html


def test_admin_list_page_renders_pagination_include(admin_client) -> None:
    """列表页仍通过 _pagination.html 走 _ui 宏，骨架替换不破坏分页引入。"""
    resp = admin_client.get('/admin/users')
    assert resp.status_code == 200
    html = _html(resp)
    assert 'app-wrapper' in html
    assert 'card-tools' in html


def test_admin_error_page_inherits_new_layout(admin_client) -> None:
    resp = admin_client.get('/admin/articles/99999/edit')
    assert resp.status_code == 404
    html = _html(resp)
    assert 'app-wrapper' in html
    assert 'app-sidebar' in html
    assert 'btn-secondary' in html
