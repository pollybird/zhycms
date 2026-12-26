"""前端模板 BS4 特征扫描（v3.4.0 M6 共用）。

供 ``check_frontend_legacy.py``（CI 门禁）与 ``check_theme_compat.py``
（主题兼容检测工具）复用，避免两处维护同一套正则。

标记口径与 ``tests/test_theme_manifest_assets.py`` 保持一致，额外补充
jQuery 弹窗调用与旧版资产路径。
"""
from __future__ import annotations

import re

# label -> 正则；命中即视为 BS4 / 旧栈写法
LEGACY_PATTERNS: dict[str, re.Pattern[str]] = {
    'BS4 交互属性': re.compile(
        r'\bdata-(?:toggle|target|dismiss|parent|ride|slide|interval)='),
    'BS4 表单类': re.compile(
        r'\b(?:form-group|custom-control|custom-select|custom-file'
        r'|form-control-file)\b'),
    'BS4 工具类': re.compile(
        r'\b(?:btn-default|btn-block|input-group-append|input-group-prepend'
        r'|dropdown-menu-right|no-gutters|float-right|float-left'
        r'|text-right|text-left|ml-auto|ml-[0-5]|mr-[0-5]|pl-[0-5]|pr-[0-5])\b'),
    'BS4 徽标': re.compile(
        r'\bbadge-(?:primary|secondary|success|danger|warning|info|light|dark)\b'),
    'BS4 组件': re.compile(r'\b(?:jumbotron|embed-responsive|sr-only)\b'),
    'BS4 媒体对象': re.compile(r'\bmedia-body\b|class="media(?:\s|")'),
    'BS4 关闭按钮': re.compile(r'class="close"'),
    'jQuery 弹窗': re.compile(r'\$\s*\([^)]*\)\s*\.\s*modal\s*\('),
    '旧版资产路径': re.compile(r'(?:jquery/3\.6\.4|bootstrap/4\.6\.2)'),
}

# 主题兼容检测关注的模板后缀（CSS 中的旧类名同样会被 legacy 样式命中）
SCAN_SUFFIXES = ('.html', '.css')


def scan_text(text: str) -> list[tuple[str, str]]:
    """返回 [(label, 首个命中的片段)]；无命中返回空列表。"""
    hits: list[tuple[str, str]] = []
    for label, pattern in LEGACY_PATTERNS.items():
        match = pattern.search(text)
        if match:
            hits.append((label, match.group(0)))
    return hits


def count_markers(text: str) -> dict[str, int]:
    """按类别统计命中次数（用于兼容检测报告）。"""
    return {
        label: len(pattern.findall(text))
        for label, pattern in LEGACY_PATTERNS.items()
    }
