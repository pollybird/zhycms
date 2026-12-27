"""v3.4.1: 文章列表查询复合索引

变更内容：
1. 为 articles 增加复合索引 ``ix_articles_list_query``，覆盖前台列表分页的
   过滤与排序组合（site_id, column_id, status, is_deleted, sort_order,
   published_at），避免大表分页退化为 filesort + 回表扫描。

幂等：新装 db.create_all 已按模型建索引；旧库由本迁移补齐，已存在则跳过。
SQLite / MySQL / PostgreSQL / openGauss / KingbaseES / DM8 / PolarDB 通用。

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-27

"""
from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

_INDEX_NAME = 'ix_articles_list_query'
_COLUMNS = ['site_id', 'column_id', 'status', 'is_deleted',
            'sort_order', 'published_at']


def _has_index(bind) -> bool:
    insp = sa.inspect(bind)
    if not insp.has_table('articles'):
        return False
    return any(ix.get('name') == _INDEX_NAME
               for ix in insp.get_indexes('articles'))


def upgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table('articles'):
        return
    if _has_index(bind):
        return
    op.create_index(_INDEX_NAME, 'articles', _COLUMNS)


def downgrade():
    bind = op.get_bind()
    if not _has_index(bind):
        return
    op.drop_index(_INDEX_NAME, table_name='articles')
