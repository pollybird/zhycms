"""架构文档与代码同步性校验（v3.3.5）。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / script), '--check'],
        cwd=str(ROOT), capture_output=True, text=True, timeout=180,
    )


def test_module_graph_is_up_to_date():
    result = _run('generate_module_graph.py')
    assert result.returncode == 0, result.stdout + result.stderr


def test_er_diagram_is_up_to_date():
    result = _run('generate_er_diagram.py')
    assert result.returncode == 0, result.stdout + result.stderr
