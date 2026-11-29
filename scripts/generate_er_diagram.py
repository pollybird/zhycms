#!/usr/bin/env python3
"""从 SQLAlchemy metadata 生成核心表 ER 图（Mermaid），写入 docs/DATABASE.md。

用法：
    python scripts/generate_er_diagram.py           # 更新文档中的 ER 图
    python scripts/generate_er_diagram.py --check   # 校验文档是否与模型同步（CI）

仅覆盖核心表（app/models）；插件表在插件启用时才导入 metadata，不在本图内。
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / 'docs' / 'DATABASE.md'
BEGIN = '<!-- BEGIN:ER -->'
END = '<!-- END:ER -->'

GROUPS = (
    ('站群与运维', (
        'sites', 'site_domains', 'site_jobs', 'site_metric_snapshots',
        'site_recycle_bin', 'backup_records', 'webhook_subscriptions',
        'webhook_events',
    )),
    ('内容与构建器', (
        'columns', 'column_fields', 'column_field_values', 'column_translations',
        'articles', 'article_field_values', 'article_translations',
        'article_versions', 'fragments', 'fragment_groups',
        'fragment_translations', 'uploaded_files', 'search_index',
        'builder_pages', 'builder_revisions',
    )),
    ('用户与权限', (
        'users', 'roles', 'permissions', 'role_permissions', 'user_roles',
        'user_column_permissions', 'user_site_permissions', 'login_logs',
        'audit_logs',
    )),
    ('系统设置', ('settings',)),
)


def _sanitize_type(col):
    raw = str(col.type) or 'TEXT'
    return re.sub(r'[^A-Za-z0-9_]', '', raw) or 'TEXT'


def _load_metadata():
    os.environ.setdefault('ZHYCMS_ENV', 'testing')
    sys.path.insert(0, str(ROOT))
    import app.models  # noqa: F401  触发全部核心模型注册
    from app.extensions import db
    return db.metadata


def _entity_block(table):
    lines = [f'    {table.name} {{']
    pk = {c.name for c in table.primary_key.columns}
    for col in table.columns:
        marks = []
        if col.name in pk:
            marks.append('PK')
        if col.foreign_keys:
            marks.append('FK')
        suffix = f' {" ".join(marks)}' if marks else ''
        lines.append(f'        {_sanitize_type(col)} {col.name}{suffix}')
    lines.append('    }')
    return lines


def _relations(tables):
    lines = []
    for table in tables:
        for col in table.columns:
            for fk in col.foreign_keys:
                parent = fk.column.table.name
                if parent in {t.name for t in tables}:
                    lines.append(
                        f'    {parent} ||--o{{ {table.name} : "{col.name}"')
    return sorted(lines)


def build_block(metadata):
    table_names = set(metadata.tables)
    grouped = set()
    blocks = []
    for title, names in GROUPS:
        tables = [metadata.tables[name] for name in sorted(names)
                  if name in table_names]
        grouped.update(t.name for t in tables)
        if not tables:
            continue
        parts = [f'#### {title}', '', '```mermaid', 'erDiagram']
        for table in tables:
            parts.extend(_entity_block(table))
        parts.extend(_relations(tables))
        parts.extend(['```', ''])
        blocks.append('\n'.join(parts))

    others = [metadata.tables[n] for n in sorted(table_names - grouped)]
    if others:
        parts = ['#### 其他', '', '```mermaid', 'erDiagram']
        for table in others:
            parts.extend(_entity_block(table))
        parts.extend(_relations(others))
        parts.extend(['```', ''])
        blocks.append('\n'.join(parts))

    group_of = {name: set(names) for _, names in GROUPS for name in names}
    cross = set()
    for table in metadata.tables.values():
        own = group_of.get(table.name, {table.name})
        for col in table.columns:
            for fk in col.foreign_keys:
                parent = fk.column.table.name
                if parent not in own:
                    cross.add(f'`{table.name}.{col.name} → {parent}.{fk.column.name}`')
    if cross:
        blocks.append('**跨域外键**：' + '、'.join(sorted(cross)) + '\n')
    return '\n'.join(blocks).rstrip()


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
    metadata = _load_metadata()
    current = DOC.read_text(encoding='utf-8')
    updated = _replace_region(current, build_block(metadata))
    if check:
        if updated != current:
            print('[generate_er_diagram] 文档 ER 图已过期，请运行：'
                  'python scripts/generate_er_diagram.py')
            return 1
        print('[generate_er_diagram] OK - ER 图与模型一致')
        return 0
    DOC.write_text(updated, encoding='utf-8')
    print(f'[generate_er_diagram] 已更新 {DOC.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
