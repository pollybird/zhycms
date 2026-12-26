#!/usr/bin/env python3
"""CI 门禁：官方前端模板不得残留 Bootstrap 4 / 旧栈写法（v3.4.0 M6）。

扫描范围（CI 强制）：
- ``app/admin/templates/**/*.html``：后台固定 modern；
- ``app/frontend/templates/builder/**``：构建器壳与组件模板，跟随当前主题栈；
- ``app/frontend/templates/themes/<builtin>/`` 下的 ``.html`` / ``.css``：
  仅 manifest 声明 ``builtin=true`` 的官方主题；
- ``app/static/js`` 与 ``app/static/builder/js`` 下的自有脚本。

不受约束（允许 legacy 写法）：
- 用户自制主题（manifest 无 ``builtin=true``）默认运行旧栈，保持零改动；
- ``app/static/vendor/**``：旧版 Bootstrap/jQuery 与兼容桥本体；
- ``app/frontend/templates/_ui/stack.html``：双栈宏按运行时栈输出标记。

同时校验 ``ui_assets()`` 引用的 vendor 文件真实存在，避免线上 404 白屏。

用法：
    python scripts/check_frontend_legacy.py          # 有违规退出 1
    python scripts/check_frontend_legacy.py --list   # 仅列出，不退出非零
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
for _p in (ROOT, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from frontend_scan import SCAN_SUFFIXES, scan_text  # noqa: E402

ADMIN_DIR = ROOT / 'app' / 'admin' / 'templates'
BUILDER_DIR = ROOT / 'app' / 'frontend' / 'templates' / 'builder'
THEMES_DIR = ROOT / 'app' / 'frontend' / 'templates' / 'themes'
STATIC_JS_DIRS = (
    ROOT / 'app' / 'static' / 'js',
    ROOT / 'app' / 'static' / 'builder' / 'js',
)


def official_themes() -> list[Path]:
    """manifest 声明 builtin=true 的官方主题目录。"""
    themes: list[Path] = []
    if not THEMES_DIR.is_dir():
        return themes
    for path in sorted(THEMES_DIR.iterdir()):
        manifest = path / 'manifest.json'
        if not path.is_dir() or not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if data.get('builtin') is True:
            themes.append(path)
    return themes


def iter_files(base: Path, suffixes: tuple[str, ...]) -> list[Path]:
    return [
        p for p in sorted(base.rglob('*'))
        if p.is_file() and p.suffix in suffixes
    ]


def collect_violations() -> list[str]:
    violations: list[str] = []
    targets: list[Path] = iter_files(ADMIN_DIR, ('.html',))
    targets.extend(iter_files(BUILDER_DIR, ('.html',)))
    for theme_dir in official_themes():
        targets.extend(iter_files(theme_dir, SCAN_SUFFIXES))
    for js_dir in STATIC_JS_DIRS:
        targets.extend(iter_files(js_dir, ('.js',)))

    for path in targets:
        try:
            text = path.read_text(encoding='utf-8')
        except OSError as exc:
            violations.append(f'{path.relative_to(ROOT)}: 读取失败：{exc}')
            continue
        for label, snippet in scan_text(text):
            violations.append(
                f'{path.relative_to(ROOT)}: {label} -> {snippet}')
    return violations


def check_vendor_files() -> list[str]:
    from app.utils.ui_assets import ASSET_MANIFEST, VENDOR_ROOT

    missing: list[str] = []
    for area, stacks in ASSET_MANIFEST.items():
        for stack, spec in stacks.items():
            for rel in spec['css'] + spec['js']:
                if not (Path(VENDOR_ROOT) / rel).is_file():
                    missing.append(f'{area}/{stack}: {rel}')
    return missing


def main(argv: list[str]) -> int:
    list_only = '--list' in argv
    violations = collect_violations()
    missing = check_vendor_files()

    if violations:
        print('[check_frontend_legacy] 发现 BS4 / 旧栈写法：')
        for item in violations:
            print(f'  - {item}')
    if missing:
        print('[check_frontend_legacy] ui_assets 引用的 vendor 文件缺失：')
        for item in missing:
            print(f'  - {item}')

    if not violations and not missing:
        print('[check_frontend_legacy] OK - 官方模板无 BS4 写法，vendor 资产齐全')
        return 0

    print(f'[check_frontend_legacy] 共 {len(violations)} 处写法、'
          f'{len(missing)} 个缺失文件')
    return 0 if list_only else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
