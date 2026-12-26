"""后台 AdminLTE 4 骨架与标记测试（v3.4.0 M1/M2）。

覆盖：登录页与后台主框架只引用 modern 资产、后台骨架类名与侧栏开关、
错误页继承新骨架、业务模板可覆盖的块（page_header/breadcrumb/content）仍生效，
以及后台模板中不再残留 Bootstrap 4 专属属性/类名。
"""
from __future__ import annotations

import re
from pathlib import Path

# 后台模板禁止残留的 BS4 写法；插件与前台主题不在本测试约束内
LEGACY_MARKERS = {
    'BS4 交互属性': re.compile(r'\bdata-(?:toggle|target|dismiss|parent|ride)='),
    'BS4 表单类': re.compile(
        r'\b(?:form-group|custom-control|custom-select|custom-file|form-control-file)\b'),
    'BS4 工具类': re.compile(
        r'\b(?:btn-default|btn-block|input-group-append|input-group-prepend'
        r'|dropdown-menu-right|no-gutters|float-right|float-left|text-right|text-left'
        r'|ml-auto|ml-[0-5]|mr-[0-5]|pl-[0-5]|pr-[0-5])\b'),
    'BS4 徽标': re.compile(r'\bbadge-(?:primary|secondary|success|danger|warning|info|light|dark)\b'),
    'jQuery 弹窗调用': re.compile(r"\.modal\('"),
    '旧版资产路径': re.compile(
        r'(?:adminlte/3\.2\.0|jquery/3\.6\.4|bootstrap/4\.6\.2|icheck-bootstrap)'),
}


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


def test_login_background_picker_renders_presets(client) -> None:
    """登录页渲染全部背景预设，默认选中其中一个并写入 cookie 的脚本。"""
    html = _html(client.get('/admin/login'))
    assert 'id="login-bg-picker"' in html
    assert html.count('class="login-bg-dot') == 6
    assert html.count('class="login-bg-dot active') == 1
    assert 'zhycms_login_bg' in html


def test_login_background_uses_saved_cookie(client) -> None:
    """cookie 指定的背景在服务端直接生效，避免页面加载后闪烁。"""
    client.set_cookie('zhycms_login_bg', 'sage')
    html = _html(client.get('/admin/login'))
    assert 'linear-gradient(135deg, #a3b8a8 0%, #76907d 100%)' in html
    assert html.count('class="login-bg-dot active') == 1


def test_login_background_invalid_cookie_falls_back(client) -> None:
    """cookie 值非法时回退到预设（随机），页面仍正常渲染。"""
    client.set_cookie('zhycms_login_bg', 'not-a-preset')
    resp = client.get('/admin/login')
    assert resp.status_code == 200
    html = _html(resp)
    assert 'style="background: linear-gradient(135deg,' in html
    assert html.count('class="login-bg-dot active') == 1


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


def test_admin_templates_contain_no_bs4_markers(app) -> None:
    """后台模板源码不应再出现 BS4 属性/类名，避免回归到双栈混用。"""
    root = Path(app.root_path) / 'admin' / 'templates' / 'admin'
    offenders: list[str] = []
    for path in sorted(root.rglob('*.html')):
        text = path.read_text(encoding='utf-8')
        for label, pattern in LEGACY_MARKERS.items():
            match = pattern.search(text)
            if match:
                offenders.append(f'{path.relative_to(root)}: {label} -> {match.group(0)}')
    assert not offenders, '后台模板仍含 BS4 写法：\n' + '\n'.join(offenders)
