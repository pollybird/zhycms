"""测试数据工厂（v2.6.0）。

轻量工厂函数，不引入 factory_boy 依赖。
所有工厂函数返回已 db.session.add 但未 commit 的对象（由调用方 commit）。
"""
from __future__ import annotations

from typing import Any

from app.extensions import db
from app.models.user import User
from app.models.column import Column
from app.models.article import Article
from app.models.workflow import STATUS_PUBLISHED


def make_user(username: str = 'testuser', password: str = 'testpass',
              is_super: bool = False, role: Any = None) -> User:
    """创建普通用户，可选绑定角色（直接写 UserRole 关联行）。"""
    from app.models.rbac import UserRole

    user = User(username=username, is_super=is_super, is_deleted=False)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    if role is not None:
        db.session.add(UserRole(user_id=user.id, role_id=role.id))
        db.session.flush()
    return user


def make_column(name: str = '测试栏目', slug: str = 'test-col',
                col_type: str = 'list', parent_id: int | None = None,
                sort_order: int = 0) -> Column:
    """创建栏目。"""
    col = Column(name=name, slug=slug, type=col_type,
                 parent_id=parent_id, sort_order=sort_order,
                 is_enabled=True, is_deleted=False)
    db.session.add(col)
    db.session.flush()
    return col


def make_article(title: str = '测试文章', column_id: int = 1,
                 status: str = STATUS_PUBLISHED, content: str = '文章正文内容',
                 author: str = '测试作者', is_deleted: bool = False,
                 sort_order: int = 0) -> Article:
    """创建文章。"""
    article = Article(
        title=title,
        column_id=column_id,
        status=status,
        content=content,
        author=author,
        is_deleted=is_deleted,
        sort_order=sort_order,
        is_enabled=(status == STATUS_PUBLISHED),
    )
    db.session.add(article)
    db.session.flush()
    return article
