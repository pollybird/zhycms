"""v3.4.1: 修正 sitemap 文章页优先级错误默认值（6.0 → 0.6）

背景：
    早期版本的 ``Setting.DEFAULTS['seo_sitemap_priority_article']`` 被写成
    ``'6.0'``（应为 ``'0.6'``）。``priority`` 是 sitemap 协议里 0.0–1.0 的
    取值，``6.0`` 属非法值，搜索引擎会忽略或告警；后台「SEO 高级」下拉框
    本身只提供 0.1–1.0，所以老站点里存下的 6.0 不会自动被纠正。

变更内容：
    1. 修正代码默认值（models/setting.py）；
    2. 本迁移把已入库的错误值 ``6.0`` 就地改成 ``0.6``（仅动值恰为 6.0 的行，
       管理员手工设过其他合法值的不受影响）。

幂等：仅匹配 value='6.0'，重复执行无副作用；降级不恢复错误值（重放即修复）。

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-27

"""
from alembic import op
import sqlalchemy as sa


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

_KEY = 'seo_sitemap_priority_article'
_WRONG_VALUE = '6.0'
_RIGHT_VALUE = '0.6'


def _settings_table() -> sa.TableClause:
    """轻量表构造：避免手写 SQL 时 key/value 在 MySQL 下的保留字转义问题。"""
    return sa.table(
        'settings',
        sa.column('site_id', sa.Integer),
        sa.column('key', sa.String),
        sa.column('value', sa.Text),
    )


def upgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table('settings'):
        return
    table = _settings_table()
    op.execute(
        table.update()
        .where(table.c.key == _KEY)
        .where(table.c.value == _WRONG_VALUE)
        .values(value=_RIGHT_VALUE)
    )


def downgrade():
    """降级不回写错误值：6.0 是 bug，保留修复结果（重放本迁移仍是修复语义）。"""
    return
