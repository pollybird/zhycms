"""前台视图 · misc（v3.3.6 自 app/frontend/views.py 拆出）。"""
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
    flash, abort, session, current_app, jsonify, send_from_directory, Response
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

@frontend_bp.route('/captcha')
def captcha() -> Response:
    code, image_data = generate_captcha()
    session['form_captcha'] = code
    resp = current_app.response_class(image_data, mimetype='image/png')
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    return resp


@frontend_bp.route('/themes/<slug>/<path:filename>')
def theme_asset(slug: str, filename: str) -> Response:
    """主题静态资源：/themes/<主题>/css、js、images、fonts 下的文件。

    主题静态资源随主题目录分发（base.html 通过 current_theme 引用）。
    安全：slug 正则校验 + 仅允许四个资源子目录 + 拒绝 .. 与反斜杠，
    send_from_directory 本身再做一层路径穿越防护。
    """
    if not THEME_SLUG_RE.match(slug or ''):
        abort(404)
    fn = (filename or '').replace('\\', '/')
    if not fn.startswith(('css/', 'js/', 'images/', 'fonts/')):
        abort(404)
    parts = [p for p in fn.split('/') if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        abort(404)
    theme_dir = os.path.join(THEMES_DIR, slug)
    if not os.path.isdir(theme_dir):
        abort(404)
    resp = send_from_directory(theme_dir, '/'.join(parts))
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@frontend_bp.route('/search')
def search() -> str:
    """全站搜索（全文搜索 + 中文分词，v2.5.1 起按当前语言检索）。"""
    keyword = (request.args.get('q') or '').strip()
    page = max(safe_int(request.args.get('page'), 1), 1)
    per_page = max(safe_int(Setting.get('search_results_per_page'), 20), 1)
    results: list[dict[str, Any]] = []
    total = 0
    if keyword:
        from ...utils.search import search_articles, build_result_url
        from ...i18n import select_locale
        results, total = search_articles(
            keyword, page=page, per_page=per_page, locale=select_locale(),
            site_id=current_site_id()
        )
    # 为每个结果生成 URL（文章 → 文章详情；产品等插件内容 → 插件路由）
    for r in results:
        r['url'] = build_result_url(r)
    return render_template(
        theme_template('search'), keyword=keyword, results=results,
        total=total, page=page, per_page=per_page,
        nav=_build_nav(), seo=_seo()
    )


@frontend_bp.route('/favicon.ico')
def favicon() -> Response:
    return send_from_directory(
        os.path.join(cast(str, current_app.static_folder), 'img'),
        'favicon.ico', mimetype='image/vnd.microsoft.icon'
    )


@frontend_bp.route('/robots.txt')
def robots() -> Response:
    """爬虫协议：默认规则 + Setting.seo_robots_custom 追加自定义规则。

    v3.3.6：后台前缀脱敏。robots.txt 是公开文件，原样写 ``Disallow: /<前缀>/``
    等于把「改过名的后台地址」直接交给扫描器；改为首尾字母 + 通配符
    （``huangjifeng`` → ``h*g``），既保留对后台路径的屏蔽效果，又不泄露原文。
    """
    from ...utils.admin_prefix import load_admin_prefix, mask_prefix_for_robots

    admin_prefix = mask_prefix_for_robots(load_admin_prefix())
    site_url = request.url_root.rstrip('/')
    lines = [
        'User-agent: *',
        f'Disallow: /{admin_prefix}/',
        'Disallow: /form/',
        'Disallow: /search',
        'Allow: /',
        '',
        f'Sitemap: {site_url}/sitemap.xml',
        '',
    ]
    # 模块8：追加后台自定义的 robots 规则
    extra = Setting.get('seo_robots_custom') or ''
    if extra:
        lines.append('# 自定义规则（来自网站设置→SEO高级）')
        lines.append(extra.rstrip('\n'))
        lines.append('')
    return current_app.response_class(
        '\n'.join(lines), mimetype='text/plain'
    )


@frontend_bp.route('/sitemap.xml')
def sitemap() -> Response:
    """站点地图：使用 Setting 配置的更新频率与优先级（栏目/文章分开）。
    只收录：首页 + 启用未删除的非外链栏目 + 启用未删除且已发布文章。
    """
    from xml.sax.saxutils import escape

    def _lastmod(dt: datetime | None) -> str:
        return dt.strftime('%Y-%m-%d') if dt else ''

    # 模块8：读取 Setting 自定义频率/优先级
    cfg_col_cf = Setting.get('seo_sitemap_changefreq_column') or 'weekly'
    cfg_art_cf = Setting.get('seo_sitemap_changefreq_article') or 'monthly'
    cfg_col_pri = Setting.get('seo_sitemap_priority_column') or '0.8'
    cfg_art_pri = Setting.get('seo_sitemap_priority_article') or '0.6'

    urls: list[dict[str, str]] = []

    # 首页
    urls.append({
        'loc': url_for('frontend.index', _external=True),
        'lastmod': '',
        'changefreq': 'daily',
        'priority': '1.0',
    })

    # 栏目页（排除链接栏目）
    columns = Column.query.filter(
        Column.site_id == current_site_id(),
        Column.is_enabled == True,
        Column.is_deleted == False,
        Column.type != 'link',
    ).order_by(Column.sort_order.desc()).all()
    for col in columns:
        loc = url_for('frontend.column_detail', slug=col.slug, _external=True)
        # 模块8：伪静态开启时使用伪静态链接（可选）
        if Setting.get('seo_rewrite_enable') == 'on':
            root = request.url_root.rstrip('/')
            loc = f'{root}/{col.slug}.html'
        urls.append({
            'loc': loc,
            'lastmod': _lastmod(col.updated_at),
            'changefreq': cfg_col_cf,
            'priority': cfg_col_pri,
        })

    # 文章页
    articles = Article.query.filter(
        Article.site_id == current_site_id(),
        Article.status == STATUS_PUBLISHED,
        Article.is_deleted == False,
    ).order_by(Article.published_at.desc()).all()
    for a in articles:
        if Setting.get('seo_rewrite_enable') == 'on':
            root = request.url_root.rstrip('/')
            loc = f'{root}/article-{a.id}.html'
        else:
            loc = url_for('frontend.article_detail', slug=a.column.slug,
                          aid=a.id, _external=True)
        urls.append({
            'loc': loc,
            'lastmod': _lastmod(a.updated_at or a.published_at),
            'changefreq': cfg_art_cf,
            'priority': cfg_art_pri,
        })

    # v2.2.0：聚合启用插件贡献的 URL（轮播图无详情页、产品详情页等）
    try:
        from ...plugin_system import collect_sitemap_urls
        urls.extend(collect_sitemap_urls(site_id=current_site_id()))
    except Exception as e:
        # 插件隔离：插件 URL 收集失败时仅生成本站内置页面
        current_app.logger.warning('收集插件 Sitemap URL 失败，已跳过：%s', e)

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        parts.append('  <url>')
        parts.append(f'    <loc>{escape(u["loc"])}</loc>')
        if u['lastmod']:
            parts.append(f'    <lastmod>{u["lastmod"]}</lastmod>')
        parts.append(f'    <changefreq>{u["changefreq"]}</changefreq>')
        parts.append(f'    <priority>{u["priority"]}</priority>')
        parts.append('  </url>')
    parts.append('</urlset>')
    parts.append('')

    return current_app.response_class(
        '\n'.join(parts), mimetype='application/xml'
    )



__all__ = ['captcha', 'theme_asset', 'search', 'favicon', 'robots', 'sitemap']
