"""前端工具脚本测试（v3.4.0 M6）。

覆盖 CI 门禁 ``check_frontend_legacy.py`` 与主题兼容检测
``check_theme_compat.py`` 的 CLI 行为。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / 'scripts' / 'check_frontend_legacy.py'
COMPAT = ROOT / 'scripts' / 'check_theme_compat.py'


def _run(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)


def test_frontend_gate_passes_on_repo() -> None:
    result = _run(GATE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'OK' in result.stdout


def test_theme_compat_reports_official_modern() -> None:
    result = _run(COMPAT, '--theme', 'default', '--json')
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)['themes'][0]
    assert report['declared_ui'] == 'bs5'
    assert report['stack'] == 'modern'
    assert report['total'] == 0
    assert report['builtin'] is True


def test_theme_compat_flags_external_legacy_theme(tmp_path: Path) -> None:
    theme = tmp_path / 'my-theme'
    theme.mkdir()
    (theme / 'manifest.json').write_text(
        json.dumps({'slug': 'my-theme', 'name': '自制主题'}), encoding='utf-8')
    (theme / 'index.html').write_text(
        '<button data-toggle="modal" data-target="#x"></button>\n'
        '<div class="form-group"></div>\n'
        '<script>$("#x").modal("show")</script>\n',
        encoding='utf-8')

    result = _run(COMPAT, '--path', str(theme), '--json')
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)['themes'][0]
    assert report['declared_ui'] is None
    assert report['stack'] == 'legacy'
    assert report['markers']['BS4 交互属性'] == 2
    assert report['markers']['BS4 表单类'] == 1
    assert report['markers']['jQuery 弹窗'] == 1
    assert '迁移' in report['suggestion']


def test_theme_compat_rejects_missing_path(tmp_path: Path) -> None:
    result = _run(COMPAT, '--path', str(tmp_path / 'nope'))
    assert result.returncode == 2
