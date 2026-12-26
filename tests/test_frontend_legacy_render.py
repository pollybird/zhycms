"""前台双栈渲染测试（v3.4.0 M3）。

验证资产按主题声明的运行时栈加载：

- 主题未声明 ``assets``（等价用户自制主题）→ 只加载 Bootstrap 4.6.2 / jQuery 3.6.4；
- 站点设置显式 ``legacy`` → 即使官方主题声明 bs5 也回退旧栈（应急开关）；
- 官方试点主题（default）→ 加载 Bootstrap 5.3.9 / jQuery 4.1.0 与兼容桥。

页面缓存按 ui_stack 分键，切换后清缓存再由下一次请求重新渲染。
"""
from __future__ import annotations

import pytest

from app.utils import themes as themes_mod


@pytest.fixture
def pilot_theme(app, monkeypatch) -> None:
    """固定当前主题为试点主题 default，避免站群 Host 匹配影响断言。"""
    monkeypatch.setattr(themes_mod, 'get_active_theme', lambda: 'default')


@pytest.fixture
def stack_auto(app) -> None:
    """用例期间把前端栈设置恢复为 auto（默认跟随主题声明）。"""
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        old = Setting.get(themes_mod.UI_STACK_SETTING_KEY)
        Setting.set(themes_mod.UI_STACK_SETTING_KEY, 'auto')
        db.session.commit()
    yield
    with app.app_context():
        Setting.set(themes_mod.UI_STACK_SETTING_KEY, old or 'auto')
        db.session.commit()


def _clear_cache() -> None:
    from app.extensions import cache
    cache.clear()


def _html(client) -> str:
    resp = client.get('/')
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


@pytest.mark.frontend_ui
def test_theme_without_assets_renders_legacy_only(client, monkeypatch, pilot_theme, stack_auto):
    """无 assets 声明的主题：页面只出现旧栈资产（用户自制主题零改动保障）。"""
    monkeypatch.setattr(themes_mod, '_read_manifest', lambda _dir: {})
    _clear_cache()
    html = _html(client)
    assert 'vendor/bootstrap/4.6.2/css/bootstrap.min.css' in html
    assert 'vendor/bootstrap/4.6.2/js/bootstrap.bundle.min.js' in html
    assert 'vendor/jquery/3.6.4/jquery.min.js' in html
    # 不能混入 modern 资产
    assert 'vendor/bootstrap/5.3.9' not in html
    assert 'vendor/jquery/4.1.0' not in html
    assert 'jquery-migrate' not in html
    assert 'compat/bs4-bridge' not in html


@pytest.mark.frontend_ui
def test_legacy_setting_forces_legacy_for_bs5_theme(client, app, pilot_theme):
    """站点设置 legacy 是应急回退开关：官方 bs5 主题也加载旧栈资产。"""
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        old = Setting.get(themes_mod.UI_STACK_SETTING_KEY)
        Setting.set(themes_mod.UI_STACK_SETTING_KEY, themes_mod.UI_STACK_LEGACY)
        db.session.commit()
    try:
        _clear_cache()
        html = _html(client)
        assert 'vendor/bootstrap/4.6.2/css/bootstrap.min.css' in html
        assert 'vendor/bootstrap/5.3.9' not in html
    finally:
        with app.app_context():
            Setting.set(themes_mod.UI_STACK_SETTING_KEY, old or 'auto')
            db.session.commit()
        _clear_cache()


@pytest.mark.frontend_ui
def test_pilot_theme_renders_modern_assets(client, pilot_theme, stack_auto):
    """官方试点主题声明 bs5：页面加载 Bootstrap 5.3.9 + jQuery 4.1.0 与兼容桥。"""
    _clear_cache()
    html = _html(client)
    assert 'vendor/bootstrap/5.3.9/css/bootstrap.min.css' in html
    assert 'vendor/bootstrap/5.3.9/js/bootstrap.bundle.min.js' in html
    assert 'vendor/jquery/4.1.0/jquery.min.js' in html
    assert 'vendor/jquery-migrate/4.0.2/jquery-migrate.min.js' in html
    assert 'vendor/compat/jquery-legacy.js' in html
    assert 'vendor/compat/bs4-bridge.js' in html
    # 旧栈资产不得混入
    assert 'vendor/bootstrap/4.6.2' not in html
    assert 'vendor/jquery/3.6.4' not in html
    # 兼容桥 CSS 只在 body.zhycms-modern 作用域生效
    assert 'zhycms-modern' in html
    # 主题 CSS 带缓存破坏参数
    assert 'themes/default/css/style.css?v=' in html
