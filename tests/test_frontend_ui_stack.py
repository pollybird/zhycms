"""前端双栈基础设施测试（v3.4.0 M0）。

覆盖：栈判定优先级、资产清单与标签渲染、缺失资产回退、
vendor 文件真实存在、asset_url 缓存破坏参数。
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest

from app.utils import themes as themes_mod
from app.utils import ui_assets as uia


@pytest.fixture(autouse=True)
def _restore_ui_stack_setting(app: Any) -> Iterator[None]:
    """前端栈配置是全局设置：用例改写后必须恢复，否则随机顺序下会污染
    「默认设置跟随主题声明」等用例。"""
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        saved = Setting.get(themes_mod.UI_STACK_SETTING_KEY)
    yield
    with app.app_context():
        Setting.set(themes_mod.UI_STACK_SETTING_KEY, saved)
        db.session.commit()


def _set_theme_declaration(monkeypatch: pytest.MonkeyPatch, ui: str | None) -> None:
    """把 manifest 读取替换为固定声明，避免依赖官方主题是否已升级。"""
    def fake_manifest(_theme_dir: str) -> dict[str, Any]:
        if ui is None:
            return {'slug': 'x', 'name': 'x'}
        return {'slug': 'x', 'name': 'x', 'assets': {'ui': ui}}
    monkeypatch.setattr(themes_mod, '_read_manifest', fake_manifest)


def _set_stack_setting(app: Any, value: str) -> None:
    from app.extensions import db
    from app.models.setting import Setting
    with app.app_context():
        Setting.set(themes_mod.UI_STACK_SETTING_KEY, value)
        db.session.commit()


@pytest.mark.frontend_ui
class TestResolveUiStack:

    def test_default_setting_follows_manifest_bs5(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs5')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_MODERN

    def test_no_declaration_falls_back_legacy(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, None)
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_LEGACY

    def test_bs4_declaration_is_legacy(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs4')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_LEGACY

    def test_site_setting_legacy_wins(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs5')
        _set_stack_setting(app, 'legacy')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_LEGACY

    def test_site_setting_modern_requires_theme_support(self, app, monkeypatch):
        """显式 modern 但主题未声明 bs5 → 回退 legacy。"""
        _set_theme_declaration(monkeypatch, None)
        _set_stack_setting(app, 'modern')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_LEGACY

    def test_site_setting_modern_with_bs5_theme(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs5')
        _set_stack_setting(app, 'modern')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_MODERN

    def test_invalid_setting_treated_as_auto(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs5')
        _set_stack_setting(app, 'not-a-stack')
        with app.app_context():
            assert themes_mod.resolve_ui_stack('default') == themes_mod.UI_STACK_MODERN


@pytest.mark.frontend_ui
class TestUiAssets:

    def test_frontend_default_is_legacy(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, None)
        with app.test_request_context('/'):
            bundle = uia.ui_assets('frontend')
            assert bundle.stack == themes_mod.UI_STACK_LEGACY
            assert 'vendor/bootstrap/4.6.2/css/bootstrap.min.css' in str(bundle.css)
            assert 'vendor/jquery/3.6.4/jquery.min.js' in str(bundle.js)
            assert '5.3.9' not in str(bundle.css) + str(bundle.js)

    def test_frontend_modern_bundle(self, app):
        with app.test_request_context('/'):
            bundle = uia.ui_assets('frontend', stack=themes_mod.UI_STACK_MODERN)
            css, js = str(bundle.css), str(bundle.js)
            assert 'vendor/bootstrap/5.3.9/css/bootstrap.min.css' in css
            assert 'vendor/compat/bs4-bridge.css' in css
            assert 'vendor/jquery/4.1.0/jquery.min.js' in js
            assert 'vendor/jquery-migrate/4.0.2/jquery-migrate.min.js' in js
            assert 'vendor/compat/jquery-legacy.js' in js
            assert 'vendor/compat/bs4-bridge.js' in js
            # 兼容桥顺序：jquery → migrate → legacy → bootstrap → bridge
            assert js.index('jquery/4.1.0') < js.index('jquery-migrate/4.0.2') \
                < js.index('compat/jquery-legacy.js') \
                < js.index('bootstrap/5.3.9') < js.index('compat/bs4-bridge.js')

    def test_admin_always_modern(self, app, monkeypatch):
        _set_theme_declaration(monkeypatch, 'bs4')
        with app.test_request_context('/'):
            bundle = uia.ui_assets('admin')
            assert bundle.stack == themes_mod.UI_STACK_MODERN
            css, js = str(bundle.css), str(bundle.js)
            assert 'vendor/adminlte/4.10.5/css/adminlte.min.css' in css
            assert 'vendor/bootstrap/5.3.9/js/bootstrap.bundle.min.js' in js
            assert 'vendor/adminlte/4.10.5/js/adminlte.min.js' in js
            assert 'vendor/bootstrap/4.6.2' not in css + js
            assert 'vendor/jquery/3.6.4' not in css + js
            assert 'icheck-bootstrap' not in css + js

    def test_missing_modern_files_fall_back_legacy(self, app, monkeypatch):
        monkeypatch.setattr(uia, '_vendor_file_exists', lambda p: False)
        with app.test_request_context('/'):
            bundle = uia.ui_assets('frontend', stack=themes_mod.UI_STACK_MODERN)
            assert bundle.stack == themes_mod.UI_STACK_LEGACY

    def test_missing_admin_files_raise(self, app, monkeypatch):
        monkeypatch.setattr(uia, '_vendor_file_exists', lambda p: False)
        with app.test_request_context('/'):
            with pytest.raises(RuntimeError):
                uia.ui_assets('admin')

    def test_unknown_area_raises(self, app):
        with app.test_request_context('/'):
            with pytest.raises(ValueError):
                uia.ui_assets('somewhere')

    def test_all_referenced_vendor_files_exist(self):
        missing = []
        for area, stacks in uia.ASSET_MANIFEST.items():
            for stack, spec in stacks.items():
                for rel in spec['css'] + spec['js']:
                    path = os.path.join(uia.VENDOR_ROOT, rel)
                    if not os.path.isfile(path):
                        missing.append(f'{area}/{stack}: {rel}')
        assert not missing, '缺失 vendor 资产：' + ', '.join(missing)

    def test_asset_url_appends_cache_version(self, app):
        from app.models.setting import Setting
        with app.test_request_context('/'):
            url = uia.asset_url('vendor/bootstrap/5.3.9/css/bootstrap.min.css')
            assert url.startswith('/static/vendor/bootstrap/5.3.9/css/bootstrap.min.css?v=')
            assert url.endswith(Setting.CMS_VERSION)


@pytest.mark.frontend_ui
class TestCompatBridges:

    @pytest.mark.parametrize('name', [
        'compat/bs4-bridge.css',
        'compat/bs4-bridge.js',
        'compat/jquery-legacy.js',
    ])
    def test_compat_file_present_and_non_empty(self, name):
        path = os.path.join(uia.VENDOR_ROOT, name)
        assert os.path.isfile(path), f'缺少兼容桥文件：{name}'
        assert os.path.getsize(path) > 200
