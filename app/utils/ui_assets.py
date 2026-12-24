"""前端资源统一出口（v3.4.0 M0）：双栈资产清单与标签渲染。

设计要点（见 ``.trae/documents/v3.4.0-前端技术栈升级方案.md``）：

- **双栈并存**：legacy = Bootstrap 4.6.2 + jQuery 3.6.4；modern = Bootstrap 5.3.9
  + jQuery 4.1.0（含 jquery-migrate 4.0.2 与两处兼容桥）。
- **按主题切换**：前台栈由 :func:`app.utils.themes.resolve_ui_stack` 决定；
  后台固定 modern，不提供 legacy 回退。
- **模板不再硬编码版本路径**：模板里只写 ``{{ ui_assets('frontend').css }}``
  与 ``{{ ui_assets('frontend').js }}``，版本升级只改本模块。
- **文件存在性校验**：modern 资产缺失时前台回退 legacy（避免用户主题白屏）；
  后台资产缺失直接抛错（fail-fast，宁可构建期暴露也不带病上线）。
"""
from __future__ import annotations

import logging
import os

from flask import url_for
from markupsafe import Markup

from ..models.setting import Setting
from .themes import UI_STACK_LEGACY, UI_STACK_MODERN, resolve_ui_stack

logger = logging.getLogger(__name__)

# app/static/vendor 的绝对路径（资产存在性校验用）
VENDOR_ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'static', 'vendor',
)

# area -> stack -> {'css': (...), 'js': (...)}；顺序即页面加载顺序
ASSET_MANIFEST: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    'frontend': {
        UI_STACK_LEGACY: {
            'css': (
                'bootstrap/4.6.2/css/bootstrap.min.css',
                'fontawesome/5.15.4/css/all.min.css',
            ),
            'js': (
                'jquery/3.6.4/jquery.min.js',
                'bootstrap/4.6.2/js/bootstrap.bundle.min.js',
            ),
        },
        UI_STACK_MODERN: {
            'css': (
                'bootstrap/5.3.9/css/bootstrap.min.css',
                'fontawesome/5.15.4/css/all.min.css',
                'compat/bs4-bridge.css',
            ),
            'js': (
                # jquery → migrate → legacy 补丁 → bootstrap → 属性桥
                'jquery/4.1.0/jquery.min.js',
                'jquery-migrate/4.0.2/jquery-migrate.min.js',
                'compat/jquery-legacy.js',
                'bootstrap/5.3.9/js/bootstrap.bundle.min.js',
                'compat/bs4-bridge.js',
            ),
        },
    },
    'admin': {
        # 后台固定 modern：升级后不存在 legacy 回退（靠完整回归 + 发布回滚兜底）
        UI_STACK_MODERN: {
            'css': (
                'fontawesome/5.15.4/css/all.min.css',
                'adminlte/4.10.5/css/adminlte.min.css',
                'compat/bs4-bridge.css',
            ),
            'js': (
                'jquery/4.1.0/jquery.min.js',
                'jquery-migrate/4.0.2/jquery-migrate.min.js',
                'compat/jquery-legacy.js',
                'bootstrap/5.3.9/js/bootstrap.bundle.min.js',
                'adminlte/4.10.5/js/adminlte.min.js',
                'compat/bs4-bridge.js',
            ),
        },
    },
}

ADMIN_UI_STACK = UI_STACK_MODERN


def _vendor_file_exists(rel_path: str) -> bool:
    """vendor 下的相对路径是否真实存在（测试可 monkeypatch）。"""
    return os.path.isfile(os.path.join(VENDOR_ROOT, rel_path))


def asset_url(filename: str) -> str:
    """静态资源 URL，统一追加 ``?v=CMS_VERSION`` 做缓存破坏。

    :param filename: 相对 ``app/static`` 的路径，如
        ``vendor/bootstrap/5.3.9/css/bootstrap.min.css``。
    """
    url = url_for('static', filename=filename)
    return f'{url}?v={Setting.CMS_VERSION}'


def _missing_files(paths: tuple[str, ...]) -> list[str]:
    return [p for p in paths if not _vendor_file_exists(p)]


class UIAssetBundle:
    """一次解析的资产集合；模板按 ``.css`` / ``.js`` 取标签。"""

    __slots__ = ('area', 'stack', 'css', 'js')

    def __init__(self, area: str, stack: str,
                 css_paths: tuple[str, ...], js_paths: tuple[str, ...]) -> None:
        self.area = area
        self.stack = stack
        self.css = Markup('\n'.join(
            f'<link rel="stylesheet" href="{asset_url("vendor/" + p)}">'
            for p in css_paths
        ))
        self.js = Markup('\n'.join(
            f'<script src="{asset_url("vendor/" + p)}"></script>'
            for p in js_paths
        ))

    def __repr__(self) -> str:
        return f'<UIAssetBundle {self.area}:{self.stack}>'


def _bundle(area: str, stack: str) -> UIAssetBundle:
    spec = ASSET_MANIFEST[area][stack]
    return UIAssetBundle(area, stack, spec['css'], spec['js'])


def ui_assets(area: str = 'frontend',
              stack: str | None = None) -> UIAssetBundle:
    """按区域与运行时栈返回资产标签集合。

    - ``area='frontend'``：默认按 :func:`resolve_ui_stack` 解析；显式传
      ``stack`` 可强制（灰度/测试用）。
    - ``area='admin'``：固定 modern，忽略 ``stack`` 与站点设置。

    modern 资产缺失时：前台回退 legacy 并告警；后台抛 ``RuntimeError``。
    """
    if area not in ASSET_MANIFEST:
        raise ValueError(f'未知的资源区域：{area}')
    if area == 'admin':
        target_stack = ADMIN_UI_STACK
    else:
        target_stack = stack or resolve_ui_stack()
        if target_stack not in ASSET_MANIFEST[area]:
            target_stack = UI_STACK_LEGACY

    spec = ASSET_MANIFEST[area][target_stack]
    missing = _missing_files(spec['css'] + spec['js'])
    if missing:
        if area == 'admin':
            raise RuntimeError(
                '后台 modern 资产缺失，请检查 app/static/vendor：' + ', '.join(missing))
        logger.warning('前台 %s 资产缺失，回退 legacy：%s', target_stack, ', '.join(missing))
        return _bundle(area, UI_STACK_LEGACY)
    return _bundle(area, target_stack)
