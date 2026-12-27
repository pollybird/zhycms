"""前台视图 · content（v3.3.6 自 app/frontend/views.py 拆出）。"""
from __future__ import annotations

import hmac
import os
import re
import time
from datetime import datetime
from typing import Any, cast
from functools import wraps
from urllib.parse import urlencode

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, session, current_app, jsonify, send_from_directory
)
from sqlalchemy.orm import selectinload
from werkzeug.wrappers import Response

from ...extensions import db
from ...models.column import Column, ColumnField
from ...models.article import Article, ArticleFieldValue
from ...models.fragment import Fragment
# 自定义表单 v2.3.0 起转为内置插件 plugins/form，前台 /form/<slug> 路由由插件蓝本提供
from ...models.setting import Setting
from ...models.workflow import STATUS_PUBLISHED
from ...utils.themes import (
    theme_template, get_column_template, get_active_theme,
    THEMES_DIR, THEME_SLUG_RE,
)
from ...utils.captcha import generate_captcha
from ...utils.helpers import safe_int
from ...sites import current_site_id, current_site
from .. import frontend_bp

from .helpers import *
from .home import _builder_published, _render_builder

@frontend_bp.route('/<slug>.html')
def rewrite_column(slug: str) -> Any:
    """伪静态：/about.html → /column/about；仅 seo_rewrite_enable=on 生效，否则 404。"""
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    return column_detail(slug)


@frontend_bp.route('/<slug>-<int:page>.html')
def rewrite_column_page(slug: str, page: int) -> Any:
    """伪静态列表分页：/about-2.html → /column/about?page=2。

    Werkzeug 对静态段更多的规则优先匹配（已实测）：
    - /about.html          → rewrite_column
    - /about-2.html        → 本视图（slug='about', page=2）
    - /news-2024-2.html    → 本视图（slug='news-2024', page=2），含 -数字 的 slug 不会误切
    """
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    if page <= 1:
        # /about-1.html 与 /about.html 等价，规范到不带分页后缀的 URL
        return redirect(f'/{slug}.html')
    return column_detail(slug, page=page)


@frontend_bp.route('/article-<int:aid>.html')
def rewrite_article(aid: int) -> Any:
    """伪静态：/article-123.html。"""
    if Setting.get('seo_rewrite_enable') != 'on':
        abort(404)
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)
    col = Column.query.filter_by(id=article.column_id, site_id=current_site_id()).first()
    if col is None or col.is_deleted or not col.is_enabled:
        abort(404)
    # 直接按栏目详情渲染，避免跳回动态参数 URL（伪静态的意义就在于此）
    return article_detail(col.slug, aid)


@frontend_bp.route('/column/<slug>')
@_try_cache('column', 'cache_ttl_column', 600)
def column_detail(slug: str, page: Any = None) -> Any:
    col = Column.query.filter_by(
        slug=slug, is_deleted=False, site_id=current_site_id()).first_or_404()
    if not col.is_enabled:
        abort(404)

    # v2.6.4：member_only 栏目仅登录前台会员可访问（跳转在父栏目/链接处理之前）
    denied = _member_only_redirect(col)
    if denied is not None:
        return denied

    nav = _build_nav()

    # 链接栏目：直接跳转
    if col.type == 'link':
        return redirect(col.link_url or '/')

    # 父栏目：根据模式处理
    if col.is_parent:
        children = col.children.filter_by(
            is_deleted=False, is_enabled=True, site_id=col.site_id
        ).order_by(
            Column.sort_order.desc(), Column.created_at.desc()
        ).all()
        if not children:
            abort(404)
        if col.parent_mode == 'first_child':
            return redirect(url_for('frontend.column_detail', slug=children[0].slug))
        return render_template(
            theme_template('column_children'),
            column=col, children=children, nav=nav, seo=_seo(column=col)
        )

    # 叶子栏目
    if col.type == 'page':
        fields = col.fields.filter_by(
            is_deleted=False, is_frontend_visible=True
        ).order_by(ColumnField.sort_order.desc()).all()
        # 模块8：对单页 HTML 注入默认 ALT（在临时副本上改，避免污染 ORM identity_map 中的真实对象）
        render_col = col
        if col.page_content:
            from copy import copy as _shallow_copy
            render_col = _shallow_copy(col)
            render_col.page_content = _inject_default_alt(col.page_content)
        # v3.0.0：单页构建布局优先，无布局回退手写模板
        page_layout = _builder_published('page', col.id)
        if page_layout is not None:
            return _render_builder(page_layout, {
                'scope': 'page', 'column': render_col, 'fields': fields,
                'nav': nav, 'seo': _seo(column=col),
            })
        tpl = get_column_template(col, 'page')
        return render_template(
            theme_template(tpl),
            column=render_col, fields=fields, nav=nav, seo=_seo(column=col)
        )
    elif col.type == 'list':
        # 分页来源：伪静态路由直接传参（/about-2.html）或查询参数（/column/about?page=2）
        if page is None:
            page = request.args.get('page', 1)
        try:
            page = max(int(page), 1)
        except (TypeError, ValueError):
            page = 1
        per_page = col.page_size or 10
        pagination = Article.query.filter_by(
            column_id=col.id, site_id=col.site_id,
            is_deleted=False, status=STATUS_PUBLISHED
        ).order_by(
            Article.sort_order.desc(), Article.published_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)
        # v3.0.0：列表构建布局优先（分页状态随请求上下文注入），无布局回退手写模板
        list_layout = _builder_published('list', col.id)
        if list_layout is not None:
            return _render_builder(list_layout, {
                'scope': 'list', 'column': col,
                'articles': pagination.items, 'pagination': pagination,
                'nav': nav, 'seo': _seo(column=col),
            })
        tpl = get_column_template(col, 'list')
        return render_template(
            theme_template(tpl),
            column=col, articles=pagination.items, pagination=pagination,
            nav=nav, seo=_seo(column=col)
        )

    abort(404)


@frontend_bp.route('/column/<slug>/article/<int:aid>')
@_try_cache('article', 'cache_ttl_article', 900, view_arg='aid')
def article_detail(slug: str, aid: int) -> Any:
    col = Column.query.filter_by(
        slug=slug, is_deleted=False, site_id=current_site_id()).first_or_404()
    # v3.4.1：字段值关系改为按需加载后，详情页显式批量取回，避免模板内逐条懒加载
    article = Article.query.options(
        selectinload(cast(Any, Article.field_values))
    ).filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.column_id != col.id or article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)

    # v2.6.4：会员栏目的文章同样仅登录前台会员可访问
    denied = _member_only_redirect(col)
    if denied is not None:
        return denied

    # v3.1.3 M8：浏览量走缓存累加 + 调度器周期合并，消除每详情请求一次写事务
    _incr_view(aid)

    nav = _build_nav()
    fields = col.fields.filter_by(is_deleted=False, is_frontend_visible=True).order_by(
        ColumnField.sort_order.desc()
    ).all()

    # 侧边栏最新文章
    latest_articles = col.articles.filter_by(
        is_deleted=False, status=STATUS_PUBLISHED, site_id=col.site_id
    ).order_by(Article.published_at.desc()).limit(8).all()

    # 上一篇/下一篇
    prev_article = Article.query.filter(
        Article.column_id == col.id,
        Article.site_id == col.site_id,
        Article.is_deleted == False,
        Article.status == STATUS_PUBLISHED,
        Article.id < article.id
    ).order_by(Article.id.desc()).first()
    next_article = Article.query.filter(
        Article.column_id == col.id,
        Article.site_id == col.site_id,
        Article.is_deleted == False,
        Article.status == STATUS_PUBLISHED,
        Article.id > article.id
    ).order_by(Article.id.asc()).first()

    # 模块8：对正文内容、摘要注入默认图片ALT（临时副本，不污染 ORM 对象）
    from copy import copy as _shallow_copy
    render_article = _shallow_copy(article)
    if render_article.content:
        render_article.content = _inject_default_alt(article.content)
    if render_article.summary:
        render_article.summary = _inject_default_alt(article.summary)
    # v2.5.0：浅拷贝不复制 ORM 关系，需手动带上 translations 供 t() 多语言取值
    render_article.translations = article.translations

    # v3.0.0：文章详情构建布局优先（栏目级 → 全局默认），无布局回退手写模板
    article_layout = _builder_published('article', col.id)
    if article_layout is not None:
        return _render_builder(article_layout, {
            'scope': 'article', 'column': col, 'article': render_article,
            'fields': fields, 'latest_articles': latest_articles,
            'prev_article': prev_article, 'next_article': next_article,
            'nav': nav, 'seo': _seo(article=article),
        })
    tpl = get_column_template(col, 'detail')
    return render_template(
        theme_template(tpl),
        column=col, article=render_article, fields=fields,
        latest_articles=latest_articles,
        prev_article=prev_article, next_article=next_article,
        nav=nav, seo=_seo(article=article)
    )


@frontend_bp.route('/article/<int:aid>')
def article_short(aid: int) -> Response:
    article = Article.query.filter_by(
        id=aid, site_id=current_site_id()).first_or_404()
    if article.is_deleted or article.status != STATUS_PUBLISHED:
        abort(404)
    return redirect(url_for('frontend.article_detail',
                            slug=article.column.slug, aid=article.id))



__all__ = ['rewrite_column', 'rewrite_column_page', 'rewrite_article', 'column_detail', 'article_detail', 'article_short']
