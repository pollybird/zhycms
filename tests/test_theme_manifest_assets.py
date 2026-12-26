"""官方主题 manifest 资产声明测试（v3.4.0 M3/M4）。

官方主题升级到 Bootstrap 5 后必须：

- manifest 声明 ``assets.ui=bs5`` 与 Bootstrap / jQuery 版本；
- 声明的版本在 ``app/static/vendor`` 中真实存在（避免线上 404 白屏）；
- 模板与主题样式不再残留 Bootstrap 4 专属属性/类名与旧版资产路径。

M3 覆盖试点主题 default / default_en，M4 覆盖其余 6 套，至此全部官方主题均为 BS5。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
THEMES_DIR = ROOT / 'app' / 'frontend' / 'templates' / 'themes'
VENDOR_DIR = ROOT / 'app' / 'static' / 'vendor'

# 已迁移到 BS5 的官方主题（M3 试点两套 + M4 其余六套）
BS5_THEMES = (
    'default', 'default_en',
    'blue', 'service', 'manufacturing', 'manufacturing_en', 'education', 'catering',
)

# 主题模板中禁止残留的 BS4 写法
LEGACY_MARKERS = {
    'BS4 交互属性': re.compile(r'\bdata-(?:toggle|target|dismiss|parent|ride|slide|interval)='),
    'BS4 表单类': re.compile(
        r'\b(?:form-group|custom-control|custom-select|custom-file|form-control-file)\b'),
    'BS4 工具类': re.compile(
        r'\b(?:btn-default|btn-block|input-group-append|input-group-prepend'
        r'|dropdown-menu-right|no-gutters|float-right|float-left|text-right|text-left'
        r'|ml-auto|ml-[0-5]|mr-[0-5]|pl-[0-5]|pr-[0-5])\b'),
    'BS4 组件类': re.compile(r'\b(?:jumbotron|embed-responsive|sr-only)\b'),
    'BS4 徽标': re.compile(
        r'\bbadge-(?:primary|secondary|success|danger|warning|info|light|dark)\b'),
    'BS4 关闭按钮': re.compile(r'class="close"'),
    '旧版资产路径': re.compile(r'(?:jquery/3\.6\.4|bootstrap/4\.6\.2)'),
}


def _manifest(slug: str) -> dict:
    path = THEMES_DIR / slug / 'manifest.json'
    assert path.is_file(), f'缺少主题 manifest：{path}'
    with open(path, encoding='utf-8') as f:
        return json.load(f)


@pytest.mark.frontend_ui
@pytest.mark.parametrize('slug', BS5_THEMES)
class TestBs5Manifest:

    def test_declares_bs5_assets(self, slug: str) -> None:
        assets = _manifest(slug).get('assets')
        assert isinstance(assets, dict), f'{slug} 未声明 assets'
        assert assets.get('ui') == 'bs5', f'{slug} 的 assets.ui 应为 bs5'
        assert assets.get('bootstrap') == '5.3.9'
        assert assets.get('jquery') == '4.1.0'

    def test_declared_vendor_files_exist(self, slug: str) -> None:
        assets = _manifest(slug)['assets']
        required = [
            f"bootstrap/{assets['bootstrap']}/css/bootstrap.min.css",
            f"bootstrap/{assets['bootstrap']}/js/bootstrap.bundle.min.js",
            f"jquery/{assets['jquery']}/jquery.min.js",
        ]
        missing = [p for p in required if not (VENDOR_DIR / p).is_file()]
        assert not missing, f'{slug} 声明的资产不存在：{", ".join(missing)}'

    def test_version_bumped_for_template_contract_change(self, slug: str) -> None:
        """模板契约变更按语义化版本升主版本（2.x → 3.0.0）。"""
        version = str(_manifest(slug).get('version') or '')
        major = version.split('.')[0]
        assert major.isdigit() and int(major) >= 3, f'{slug} 版本未随模板升级：{version}'

    def test_base_uses_ui_assets_and_modern_marker(self, slug: str) -> None:
        html = (THEMES_DIR / slug / 'base.html').read_text(encoding='utf-8')
        assert "ui_assets('frontend')" in html
        assert 'zhycms-modern' in html
        assert 'data-bs-toggle="collapse"' in html
        assert 'navbar-nav me-auto' in html

    def test_templates_contain_no_bs4_markers(self, slug: str) -> None:
        theme_dir = THEMES_DIR / slug
        offenders: list[str] = []
        for path in sorted(theme_dir.rglob('*')):
            if path.suffix not in ('.html', '.css'):
                continue
            text = path.read_text(encoding='utf-8')
            for label, pattern in LEGACY_MARKERS.items():
                match = pattern.search(text)
                if match:
                    offenders.append(
                        f'{path.relative_to(theme_dir)}: {label} -> {match.group(0)}')
        assert not offenders, f'{slug} 主题仍含 BS4 写法：\n' + '\n'.join(offenders)


@pytest.mark.frontend_ui
def test_bs5_theme_template_count_matches_manifest() -> None:
    """必备模板齐全（升级过程不得误删模板文件）。"""
    from app.utils.themes import THEME_REQUIRED_FILES
    for slug in BS5_THEMES:
        theme_dir = THEMES_DIR / slug
        missing = [f for f in THEME_REQUIRED_FILES if not os.path.isfile(theme_dir / f)]
        assert not missing, f'{slug} 缺少必备模板：{missing}'
