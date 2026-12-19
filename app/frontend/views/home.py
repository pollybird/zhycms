"""前台视图 · home（v3.3.6 自 app/frontend/views.py 拆出）。"""
from __future__ import annotations

import hmac
import os
import re
import time
from datetime import datetime
from typing import Any
from functools import wraps
from urllib.parse import urlencode

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, session, current_app, jsonify, send_from_directory
)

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

def _home_section_data() -> dict[str, tuple[Column | None, list[Article]]]:
    """v3.1.3 M9（GitCode issue #3）：首页各栏目区块批量拉取，替代逐栏目子查询。

    原实现 9 个 slug 各发 1~3 条 SQL（栏目 + 子栏目 + 文章），单页首页约 20+ 条；
    收口为 3 条 SQL：目标栏目一次、全部子栏目一次、跨栏目文章一次，内存分组取前 N。
    返回 {slug: (col_or_None, articles)}，模板上下文契约与原 _home_column_articles 一致。
    """
    slugs = list(_HOME_SECTION_LIMITS)
    sid = current_site_id()
    cols = Column.query.filter(
        Column.slug.in_(slugs),
        Column.site_id == sid,
        Column.is_enabled == True,
        Column.is_deleted == False,
    ).all()
    parent_ids = [c.id for c in cols]
    child_ids_by_parent: dict[int, list[int]] = {}
    if parent_ids:
        for ch in Column.query.filter(
            Column.parent_id.in_(parent_ids),
            Column.site_id == sid,
            Column.is_deleted == False,
            Column.is_enabled == True,
        ).all():
            child_ids_by_parent.setdefault(ch.parent_id, []).append(ch.id)

    all_ids = set(parent_ids)
    for ids in child_ids_by_parent.values():
        all_ids.update(ids)
    articles_by_col: dict[int, list[Article]] = {}
    if all_ids:
        for a in Article.query.filter(
            Article.column_id.in_(all_ids),
            Article.site_id == sid,
            Article.is_deleted == False,
            Article.status == STATUS_PUBLISHED,
        ).order_by(Article.sort_order.desc(), Article.published_at.desc()).all():
            articles_by_col.setdefault(a.column_id, []).append(a)

    result: dict[str, tuple[Column | None, list[Article]]] = {}
    col_by_slug = {c.slug: c for c in cols}
    for slug, limit in _HOME_SECTION_LIMITS.items():
        col = col_by_slug.get(slug)
        if col is None:
            result[slug] = (None, [])
            continue
        arts = list(articles_by_col.get(col.id, []))
        for cid in child_ids_by_parent.get(col.id, []):
            arts.extend(articles_by_col.get(cid, []))
        # 父+子栏目合并后重排：sort_order 降序 → published_at 降序（与原单栏目查询序一致）
        arts.sort(key=lambda a: (a.sort_order or 0, a.published_at or datetime.min),
                  reverse=True)
        result[slug] = (col, arts[:limit])
    return result


def _builder_published(scope: str, column_id: int | None = None) -> Any:
    """v3.0.0：取已发布构建布局（无则 None），集中一处便于视图双轨分支。"""
    try:
        from ...builder.service import get_published_layout
        return get_published_layout(scope, column_id)
    except Exception:
        current_app.logger.exception('构建器布局读取失败，回退手写模板')
        return None


def _render_builder(layout: Any, page_ctx: dict[str, Any]) -> str:
    """v3.0.0：渲染构建器页面（继承当前主题 base.html）。"""
    from ...builder.renderer import render_builder_page
    return render_builder_page(layout, page_ctx)


@frontend_bp.route('/')
@_try_cache('index', 'cache_ttl_index', 600)
def index() -> str:
    nav = _build_nav()

    # v3.0.0：首页存在已发布构建布局时走构建器，否则保持手写模板（双轨兜底）
    home_layout = _builder_published('home')
    if home_layout is not None:
        return _render_builder(home_layout, {
            'scope': 'home', 'nav': nav, 'seo': _seo(),
        })

    top_pages = Column.query.filter_by(
        parent_id=None, type='page', is_enabled=True, is_deleted=False,
        site_id=current_site_id()
    ).order_by(Column.sort_order.desc()).first()

    # 友情链接改由 friend_link 插件提供（模板全局函数 friend_links()，禁用时返回 []）

    # v3.1.3 M9：前 3 个 list 栏目的最新文章批量拉取，替代逐栏目子查询
    list_columns = Column.query.filter_by(
        type='list', is_enabled=True, is_deleted=False, site_id=current_site_id()
    ).all()
    latest_articles: list[tuple[Column, Article]] = []
    latest_cols = list_columns[:3]
    if latest_cols:
        lc_ids = [c.id for c in latest_cols]
        by_col: dict[int, list[Article]] = {}
        for a in Article.query.filter(
            Article.column_id.in_(lc_ids),
            Article.site_id == current_site_id(),
            Article.is_deleted == False,
            Article.status == STATUS_PUBLISHED,
        ).order_by(Article.published_at.desc()).all():
            by_col.setdefault(a.column_id, []).append(a)
        for col in latest_cols:
            for a in by_col.get(col.id, [])[:5]:
                latest_articles.append((col, a))

    # v3.1.3 M9：行业主题首页数据批量拉取（原 9 次 _home_column_articles → 3 条 SQL）
    sections = _home_section_data()
    about_col = Column.query.filter_by(
        slug='about', is_enabled=True, is_deleted=False, site_id=current_site_id()
    ).first()
    products_col, products = sections['products']
    services_col, services = sections['services']
    news_col, news = sections['news']
    cases_col, cases = sections['cases']
    courses_col, courses = sections['courses']
    teachers_col, teachers = sections['teachers']
    campus_news_col, campus_news = sections['campus-news']
    dishes_col, dishes = sections['dishes']
    food_news_col, food_news = sections['food-news']

    # 图片默认 ALT 注入（对内容型单页的 page_content，留空由单页渲染处处理）
    return render_template(
        theme_template('index'),
        nav=nav,
        first_page=top_pages, latest_articles=latest_articles,
        about_col=about_col,
        products_col=products_col, products=products,
        services_col=services_col, services=services,
        news_col=news_col, news=news,
        cases_col=cases_col, cases=cases,
        courses_col=courses_col, courses=courses,
        teachers_col=teachers_col, teachers=teachers,
        campus_news_col=campus_news_col, campus_news=campus_news,
        dishes_col=dishes_col, dishes=dishes,
        food_news_col=food_news_col, food_news=food_news,
        seo=_seo()
    )



__all__ = ['_home_section_data', '_builder_published', '_render_builder', 'index']
