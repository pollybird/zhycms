#!/usr/bin/env python3
"""生成 app/ 包级模块依赖图（Mermaid），写入 docs/ARCHITECTURE.md。

用法：
    python scripts/generate_module_graph.py           # 更新文档中的模块依赖图
    python scripts/generate_module_graph.py --check   # 校验文档是否与代码同步（CI）

依赖图按「包级组件」聚合：app/admin、app/models、app/utils 等子包为独立节点，
app/ 根目录下的单文件模块（factory.py、config.py 等）统一归入 app 节点。
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'app'
DOC = ROOT / 'docs' / 'ARCHITECTURE.md'
BEGIN = '<!-- BEGIN:MODULE_GRAPH -->'
END = '<!-- END:MODULE_GRAPH -->'


def _module_name(path):
    rel = path.relative_to(ROOT).with_suffix('')
    parts = list(rel.parts)
    if parts and parts[-1] == '__init__':
        parts = parts[:-1]
    return '.'.join(parts)


def _component(target):
    parts = target.split('.')
    if not parts or parts[0] != 'app':
        return None
    if len(parts) >= 2 and (APP / parts[1]).is_dir():
        return f'app.{parts[1]}'
    return 'app'


def _resolve(module, is_package, level, node_module):
    if level == 0:
        return node_module or ''
    pkg_parts = module.split('.') if is_package else module.split('.')[:-1]
    drop = level - 1
    base = pkg_parts[:len(pkg_parts) - drop] if drop else pkg_parts
    if node_module:
        return '.'.join(base + node_module.split('.'))
    return '.'.join(base)


def _iter_edges(path):
    module = _module_name(path)
    is_package = path.name == '__init__.py'
    source = _component(module)
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = _resolve(module, is_package, node.level or 0, node.module)
            if not base:
                continue
            if node.module:
                targets = [base]
            else:
                targets = [f'{base}.{alias.name}' for alias in node.names]
        for target in targets:
            dest = _component(target)
            if source and dest and source != dest:
                yield source, dest


def build_graph():
    edges = set()
    for path in sorted(APP.rglob('*.py')):
        if '__pycache__' in path.parts:
            continue
        edges.update(_iter_edges(path))
    lines = ['```mermaid', 'graph TD']
    for src, dest in sorted(edges):
        lines.append(f'    {src} --> {dest}')
    lines.append('```')
    return '\n'.join(lines)


def _replace_region(text, block):
    if BEGIN not in text or END not in text:
        raise SystemExit(f'[{DOC.name}] 缺少标记区域 {BEGIN} / {END}')
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f'{head}{BEGIN}\n{block}\n{END}{tail}'


def main():
    check = '--check' in sys.argv
    if not DOC.is_file():
        raise SystemExit(f'缺少文档：{DOC}')
    current = DOC.read_text(encoding='utf-8')
    updated = _replace_region(current, build_graph())
    if check:
        if updated != current:
            print('[generate_module_graph] 文档模块依赖图已过期，请运行：'
                  'python scripts/generate_module_graph.py')
            return 1
        print('[generate_module_graph] OK - 模块依赖图与代码一致')
        return 0
    DOC.write_text(updated, encoding='utf-8')
    print(f'[generate_module_graph] 已更新 {DOC.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
