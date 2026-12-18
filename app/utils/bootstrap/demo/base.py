"""演示数据公共辅助。"""
from __future__ import annotations

from datetime import datetime

from ....extensions import db
from ....models.article import Article
from ....models.column import Column


# 演示图片根路径（/static/uploads/demo/ 下的文件）
_DEMO_IMG = '/static/uploads/demo'


def _add_article(
    column: Column,
    title: str,
    summary: str,
    content: str,
    published_at: datetime,
    sort_order: int = 50,
    cover: str | None = None,
) -> None:
    """添加文章。"""
    article = Article(
        column_id=column.id,
        title=title,
        summary=summary,
        content=content,
        author='管理员',
        source='本站',
        sort_order=sort_order,
        is_enabled=True,
        published_at=published_at,
        cover=cover,
    )
    db.session.add(article)
