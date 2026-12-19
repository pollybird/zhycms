"""为演示站点发布默认构建布局。"""
from __future__ import annotations

from typing import cast

from flask import current_app

from ....extensions import db
from ....models.column import Column


def _seed_builder_demo_layouts() -> None:
    """v3.0.0：为演示站点发布默认构建布局。

    首页 + 文章详情（全局默认）+ 全部叶子单页/列表栏目（各自作用域 fixture），
    让初始化向导生成的演示站开箱即展示可视化构建效果。
    """
    from ....builder import service as bsvc
    from ....models.builder import BuilderPage
    from ....models.column import Column

    def _publish(scope: str, column_id: int | None) -> None:
        try:
            page, err = bsvc.init_default_layout(scope, column_id)
            if err:
                return
            bsvc.publish_page(cast(BuilderPage, page), note='演示数据默认布局')
        except Exception as e:
            db.session.rollback()
            current_app.logger.warning('发布演示默认布局失败（%s/%s）：%s', scope, column_id, e)

    _publish('home', None)
    _publish('article', None)
    for col in Column.query.filter_by(is_deleted=False).all():
        if col.is_parent:
            continue
        if col.type == 'page':
            _publish('page', col.id)
        elif col.type == 'list':
            _publish('list', col.id)
    bsvc._clear_cache()
