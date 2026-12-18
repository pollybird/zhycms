"""SQL LIKE 回退后端（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from flask import current_app

from ...extensions import db
from ...models.article import Article, ArticleTranslation, STATUS_PUBLISHED
from ...models.column import Column
from ..db_utils import escape_like, LIKE_ESCAPE
from .base import SearchBackend
from .documents import TYPE_ARTICLE, _index_locales, _search_locale
from .providers import get_search_providers


# ============================================================
# SQL LIKE 后端（回退/默认）
# ============================================================

class SqlLikeBackend(SearchBackend):
    """使用 SQL LIKE 的简单搜索后端（文章 + 启用插件内容，支持翻译表匹配）。"""

    def index_article(self, article: Any) -> None:
        pass  # SQL 后端无需索引

    def unindex_article(self, article_id: int) -> None:
        pass

    def _search_articles(
        self,
        like: str,
        loc: str,
        page: int,
        per_page: int,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """文章 LIKE 检索（非默认语言同时匹配翻译表）。返回 (items, total)。"""
        from ..i18n_content import t_field, get_default_locale
        q = Article.query.filter(
            Article.is_deleted == False,  # noqa: E712
            Article.status == STATUS_PUBLISHED,
        )
        if site_id is not None:
            q = q.filter(Article.site_id == site_id)
        main_match = db.or_(
            Article.title.like(like, escape=LIKE_ESCAPE),
            Article.summary.like(like, escape=LIKE_ESCAPE),
            Article.content.like(like, escape=LIKE_ESCAPE),
        )
        if loc != get_default_locale():
            # 非默认语言：命中翻译表，或命中主表（未翻译文章回退）
            trans_ids = db.session.query(ArticleTranslation.article_id).filter(
                ArticleTranslation.locale == loc,
                db.or_(
                    ArticleTranslation.title.like(like, escape=LIKE_ESCAPE),
                    ArticleTranslation.summary.like(like, escape=LIKE_ESCAPE),
                    ArticleTranslation.content.like(like, escape=LIKE_ESCAPE),
                )
            )
            q = q.filter(db.or_(Article.id.in_(trans_ids), main_match))
        else:
            q = q.filter(main_match)
        pagination = q.order_by(Article.published_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        items: list[dict[str, Any]] = []
        for a in pagination.items:
            col = db.session.get(Column, a.column_id)
            items.append({
                'id': a.id,
                'uid': f'{TYPE_ARTICLE}:{a.id}',
                'type': TYPE_ARTICLE,
                'title': t_field(a, 'title', loc) or a.title or '',
                'summary': t_field(a, 'summary', loc) or '',
                'column_id': a.column_id,
                'column_name': (t_field(col, 'name', loc) or col.name or '') if col else '',
                'column_slug': col.slug if col else '',
                'published_at': a.published_at,
                'url': None,
            })
        return items, pagination.total

    def search(
        self,
        keyword: str,
        page: int = 1,
        per_page: int = 20,
        locale: str | None = None,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """合并检索文章与启用插件内容（各来源取当前页窗口后按时间归并排序）。"""
        # v3.1.9 VULN-010：转义 LIKE 通配符，避免 %/_ 放大结果集
        like = f'%{escape_like(keyword)}%'
        loc = _search_locale(locale)
        # 各来源取前 page*per_page 条，保证归并后当前页数据完整
        window = page * per_page
        items, total = self._search_articles(like, loc, 1, window, site_id=site_id)
        import inspect
        for prov in get_search_providers().values():
            try:
                # v3.2.2：向插件传递 site_id；旧版插件签名无该参数时保持兼容
                kwargs: dict[str, Any] = {'page': 1, 'per_page': window}
                params: Any
                try:
                    params = inspect.signature(prov.sql_search).parameters
                except (TypeError, ValueError):
                    params = {}
                if 'site_id' in params:
                    kwargs['site_id'] = site_id
                p_items, p_total = prov.sql_search(keyword, loc, **kwargs)
                if site_id is not None:
                    # 纵深防御：即使插件未按站点过滤，也不让跨站结果串出
                    p_items = [x for x in p_items or []
                               if int(x.get('site_id') or 0) == int(site_id)]
                    p_total = len(p_items)
                items.extend(p_items or [])
                total += (p_total or 0)
            except Exception:
                current_app.logger.exception(
                    '插件 %s SQL 兜底搜索失败', prov.type)
        items.sort(key=lambda x: x.get('published_at') or datetime.min,
                   reverse=True)
        start = (page - 1) * per_page
        return items[start:start + per_page], total

    def rebuild_all(self) -> tuple[int, int]:
        count = Article.query.filter_by(is_deleted=False).count()
        for prov in get_search_providers().values():
            try:
                for loc in _index_locales():
                    count += sum(1 for _ in prov.iter_docs(loc))
            except Exception:
                current_app.logger.exception(
                    '插件 %s 重建计数失败', prov.type)
        return count, 0

    def health(self) -> tuple[bool, str]:
        return True, 'SQL LIKE（无需外部服务）'

