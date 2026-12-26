#!/usr/bin/env python3
"""主题前端栈兼容检测工具（v3.4.0 M6）。

对主题目录输出：
- manifest 是否声明 ``assets.ui``（未声明 → 按 legacy 旧栈运行）；
- BS4 特征计数（``data-toggle``、``form-group``、``$().modal(`` 等）；
- 建议动作（保持旧栈 / 迁移后声明 bs5）。

默认扫描 ``app/frontend/templates/themes`` 下全部主题；也支持检测单个主题
或外部目录（如用户上传的主题包解压目录）。后台主题管理页可复用 ``--json``
输出的字段展示徽标。

用法：
    python scripts/check_theme_compat.py
    python scripts/check_theme_compat.py --theme default
    python scripts/check_theme_compat.py --path /tmp/my-theme --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
for _p in (ROOT, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from frontend_scan import SCAN_SUFFIXES, count_markers  # noqa: E402

THEMES_DIR = ROOT / 'app' / 'frontend' / 'templates' / 'themes'


def read_manifest(theme_dir: Path) -> dict[str, Any]:
    path = theme_dir / 'manifest.json'
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def inspect(theme_dir: Path) -> dict[str, Any]:
    manifest = read_manifest(theme_dir)
    assets = manifest.get('assets')
    declared_ui = None
    if isinstance(assets, dict):
        raw = assets.get('ui')
        if isinstance(raw, str) and raw.strip():
            declared_ui = raw.strip().lower()

    totals = {label: 0 for label in count_markers('')}
    files = 0
    for path in sorted(theme_dir.rglob('*')):
        if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
            continue
        files += 1
        try:
            text = path.read_text(encoding='utf-8')
        except OSError:
            continue
        for label, count in count_markers(text).items():
            totals[label] += count
    total = sum(totals.values())

    if declared_ui == 'bs5':
        stack = 'modern'
        if total:
            suggestion = (
                f'已声明 bs5，但仍有 {total} 处 BS4 写法；'
                '请按 docs/THEME_TEMPLATE_API.md 完成迁移')
        else:
            suggestion = 'modern 栈就绪，无需处理'
    elif declared_ui == 'bs4':
        stack = 'legacy'
        suggestion = '显式声明旧栈（bs4），继续使用 Bootstrap 4.6.2 / jQuery 3.6.4'
    else:
        stack = 'legacy'
        if total:
            suggestion = (
                f'未声明 assets，按 legacy 旧栈运行（{total} 处 BS4 写法，零改动兼容）；'
                '如需升级 BS5，迁移后声明 assets.ui=bs5')
        else:
            suggestion = (
                '未声明 assets，当前按 legacy 运行；模板已无 BS4 写法，'
                '可声明 assets.ui=bs5 切换到新栈')

    return {
        'slug': manifest.get('slug') or theme_dir.name,
        'name': manifest.get('name') or theme_dir.name,
        'path': str(theme_dir),
        'builtin': manifest.get('builtin') is True,
        'declared_ui': declared_ui,
        'stack': stack,
        'files': files,
        'markers': totals,
        'total': total,
        'suggestion': suggestion,
    }


def resolve_targets(args: argparse.Namespace) -> list[Path]:
    if args.path:
        return [Path(p).expanduser().resolve() for p in args.path]
    if args.theme:
        return [THEMES_DIR / slug for slug in args.theme]
    if not THEMES_DIR.is_dir():
        return []
    return [
        p for p in sorted(THEMES_DIR.iterdir())
        if p.is_dir() and (p / 'manifest.json').is_file()
    ]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description='检测主题前端栈声明与 Bootstrap 4 残留')
    parser.add_argument('--theme', action='append', metavar='SLUG',
                        help='主题 slug（可重复）；默认全部官方/内置主题')
    parser.add_argument('--path', action='append', metavar='DIR',
                        help='主题目录（可重复），用于检测外部/上传主题')
    parser.add_argument('--json', action='store_true',
                        help='输出 JSON（后台徽标等机器消费）')
    args = parser.parse_args(argv)

    targets = resolve_targets(args)
    missing = [str(p) for p in targets if not p.is_dir()]
    if missing:
        print('[check_theme_compat] 目录不存在：' + '、'.join(missing))
        return 2
    if not targets:
        print('[check_theme_compat] 未找到任何主题目录')
        return 2

    reports = [inspect(p) for p in targets]
    if args.json:
        print(json.dumps({'themes': reports}, ensure_ascii=False, indent=2))
        return 0

    for index, report in enumerate(reports):
        if index:
            print()
        origin = '官方' if report['builtin'] else '自制/第三方'
        declared = report['declared_ui'] or '未声明'
        print(f"主题：{report['slug']}（{report['name']}，{origin}）")
        print(f"  声明：assets.ui={declared} → {report['stack']} 栈")
        if report['total']:
            detail = '、'.join(
                f'{label} {count}'
                for label, count in report['markers'].items() if count)
            print(f"  残留：{report['total']} 处（{detail}）")
        else:
            print('  残留：0 处')
        print(f"  建议：{report['suggestion']}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
