"""演示数据公共辅助。"""
from ....extensions import db
from ....models.article import Article


# 演示图片根路径（/static/uploads/demo/ 下的文件）
_DEMO_IMG = '/static/uploads/demo'


def _add_article(column, title, summary, content, published_at, sort_order=50, cover=None):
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
