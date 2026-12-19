"""产品插件：前台模板函数（注册为 Jinja 全局，核心自动包裹启停守卫）。

- product_list_data(column)   栏目产品分页（themes/<主题>/list_product.html 专用）
- product_latest(slug, limit) 首页等处的产品卡片数据
- frontend_product_url(p)     产品详情 URL（伪静态开 → /product-{id}.html，关 → 动态 URL）
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

from flask import request, url_for

from app.models.setting import Setting

if TYPE_CHECKING:
    from app.models.column import Column
    from .models import Product

logger = logging.getLogger(__name__)


def frontend_product_url(product: Product, column: Column | None = None) -> str:
    """产品详情 URL：伪静态开启用 /product-{id}.html，否则动态 URL。"""
    if Setting.get('seo_rewrite_enable') == 'on':
        return f'/product-{product.id}.html'
    col = cast('Column', column or product.column)
    try:
        return url_for('product_frontend.product_detail_by_column',
                       slug=col.slug, pid=product.id)
    except Exception as e:
        # 路由不可用（插件前台蓝本未注册）时退回动态地址
        logger.warning('生成产品详情 URL 失败，回退动态地址：%s', e)
        return f'/column/{col.slug}/product/{product.id}'


def product_brief(product: Product, column: Column | None = None) -> dict[str, Any]:
    """产品摘要（列表/卡片用，不含正文大字段）。

    v2.5.0：title/summary 按当前 locale 取翻译，无翻译回退主表默认语言。
    """
    from app.utils.i18n_content import t_field

    col = column or cast('Column | None', product.column)
    return {
        'id': product.id,
        'title': t_field(product, 'title') or '',
        'summary': t_field(product, 'summary') or '',
        'cover': product.cover_url(),
        'sort_order': product.sort_order,
        'url': frontend_product_url(product, col),
        'column': {'id': col.id, 'name': col.name, 'slug': col.slug}
        if col is not None else None,
    }


def product_list_data(
    column: Column | None, page: int | str | None = None,
) -> dict[str, Any]:
    """栏目产品分页数据。product_list.html 中：
    {% set pdata = product_list_data(column) %}。
    插件未启用时守卫返回 {'items': [], 'pagination': None}。
    """
    from .models import Product

    if page is None:
        page = request.args.get('page', 1)
        # 伪静态路由把页码放在 view_args 里
        view_page = (request.view_args or {}).get('page')
        if view_page is not None and column is not None \
                and (request.view_args or {}).get('slug') == column.slug:
            page = view_page
    try:
        page = max(int(page), 1)
    except (TypeError, ValueError):
        page = 1
    per_page = (column.page_size or 10) if column is not None else 10

    q = Product.query.filter_by(
        column_id=cast('Column', column).id, is_enabled=True, is_deleted=False
    ).order_by(Product.sort_order.desc(), Product.id.desc())
    pagination = q.paginate(page=page, per_page=per_page, error_out=False)
    return {
        'items': [product_brief(p, column) for p in pagination.items],
        'pagination': pagination,
    }


def product_latest(
    column_slug: str, limit: int | str | None = 8,
) -> list[dict[str, Any]]:
    """指定栏目（按 slug，含其启用子栏目）的最新产品卡片数据；栏目不存在返回 []。"""
    from app.models.column import Column
    from app.sites import current_site_id
    from .models import Product

    col: Column | None = Column.query.filter_by(
        slug=column_slug, is_enabled=True, is_deleted=False,
        site_id=current_site_id()).first()
    if col is None:
        return []
    col_ids = [col.id]
    for child in col.children.filter_by(is_enabled=True, is_deleted=False).all():
        col_ids.append(child.id)
    products: list[Product] = Product.query.filter(
        Product.column_id.in_(col_ids),
        Product.is_enabled == True,   # noqa: E712
        Product.is_deleted == False,  # noqa: E712
    ).order_by(Product.sort_order.desc(), Product.id.desc()) \
        .limit(max(int(limit or 8), 1)).all()
    return [product_brief(p) for p in products]
