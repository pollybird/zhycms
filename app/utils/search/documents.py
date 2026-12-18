"""索引文档构造与多语言辅助（v3.3.6 自 app/utils/search.py 拆出）。

无内部后端依赖，处于搜索包依赖最底层。
"""
from __future__ import annotations

import os
import re
import html as html_lib
from datetime import datetime
from typing import Any

from flask import current_app

from ...models.article import Article, STATUS_PUBLISHED
from ...models.column import Column


# 内容类型标识（索引文档 uid 前缀）
TYPE_ARTICLE = 'article'


# ============================================================
# 工具函数
# ============================================================

def _strip_html(text: str) -> str:
    """去除 HTML 标签并反转义实体。"""
    if not text:
        return ''
    # 先移除 script/style 内容
    text = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', text, flags=re.DOTALL | re.IGNORECASE)
    # 再移除所有标签
    text = re.sub(r'<[^>]+>', '', text)
    # 反转义 HTML 实体
    text = html_lib.unescape(text)
    # 压缩空白
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _get_index_root() -> str:
    """返回 Tantivy 索引根目录 instance/search_index/。"""
    base = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))
    root = os.path.join(base, 'instance', 'search_index')
    os.makedirs(root, exist_ok=True)
    return root


def _get_index_dir(locale: str) -> str:
    """返回某语言的 Tantivy 索引目录 instance/search_index/<locale>/。"""
    from app.utils import search as _pkg
    d = os.path.join(_pkg._get_index_root(), locale)
    os.makedirs(d, exist_ok=True)
    return d


# ---------- 多语言辅助 ----------

def _index_locales() -> list[str]:
    """返回需要维护索引的语言代码列表。

    i18n 开启：默认语言 + 全部可用语种；关闭：仅默认语言。
    """
    try:
        from ..i18n_content import i18n_enabled, get_available_locales, get_default_locale
        default = get_default_locale()
        if i18n_enabled():
            locs = list(get_available_locales())
            if default not in locs:
                locs.insert(0, default)
            return locs
        return [default]
    except Exception as e:
        current_app.logger.warning('解析索引语言列表失败，回退 zh：%s', e)
        return ['zh']


def _search_locale(locale: str | None) -> str:
    """归一化搜索语言：i18n 关闭或 locale 无效时回退默认语言。"""
    try:
        from ..i18n_content import i18n_enabled, get_available_locales, get_default_locale
        default = get_default_locale()
        if not i18n_enabled():
            return default
        if locale and locale in get_available_locales():
            return locale
        return default
    except Exception as e:
        current_app.logger.warning('解析搜索语言失败，回退 zh：%s', e)
        return 'zh'


def _localized_text(article: Article, col: Column | None, locale: str) -> dict[str, Any]:
    """解析文章在指定语言下的检索字段（翻译 → 回退主表）。"""
    from ..i18n_content import t_field
    title = t_field(article, 'title', locale) or article.title or ''
    content = _strip_html(t_field(article, 'content', locale) or article.content or '')
    summary = t_field(article, 'summary', locale) or article.summary or ''
    column_name = ''
    if col is not None:
        column_name = t_field(col, 'name', locale) or col.name or ''
    return {
        'title': title,
        'content': content,
        'summary': summary or '',
        'column_name': column_name,
        'column_slug': col.slug if col else '',
    }


def _build_doc(
    article: Article, col: Column | None, locale: str, meili: bool = False
) -> dict[str, Any]:
    """构造文章写入索引的文档 dict。meili=True 时日期转 ISO 字符串。"""
    fields = _localized_text(article, col, locale)
    published = article.published_at or datetime.now()
    doc: dict[str, Any] = {
        'id': article.id,
        'uid': f'{TYPE_ARTICLE}:{article.id}',
        'type': TYPE_ARTICLE,
        'title': fields['title'],
        'content': fields['content'],
        'summary': fields['summary'],
        'column_id': article.column_id,
        'column_name': fields['column_name'],
        'column_slug': fields['column_slug'],
        'site_id': int(getattr(article, 'site_id', 0) or 0),
        'published_at': published.isoformat() if meili else published,
        'status': article.status or STATUS_PUBLISHED,
    }
    if meili:
        doc['is_deleted'] = False
    return doc


def _provider_doc(
    prov: Any, raw: dict[str, Any], meili: bool = False
) -> dict[str, Any]:
    """归一化插件提供者产出的文档 dict 为索引文档。

    raw 至少含 id / title；content 可为 HTML（统一剥标签）；published_at 为
    datetime；提供者只需保证仅产出上架且未删除的内容。
    """
    published = raw.get('published_at') or datetime.now()
    doc: dict[str, Any] = {
        'id': raw.get('id'),
        'uid': f'{prov.type}:{raw.get("id")}',
        'type': prov.type,
        'title': raw.get('title') or '',
        'content': _strip_html(raw.get('content') or ''),
        'summary': raw.get('summary') or '',
        'column_id': raw.get('column_id'),
        'column_name': raw.get('column_name') or '',
        'column_slug': raw.get('column_slug') or '',
        'site_id': int(raw.get('site_id') or 0),
        'published_at': published.isoformat() if meili else published,
        'status': STATUS_PUBLISHED,
    }
    if meili:
        doc['is_deleted'] = False
    return doc


def _result_item(doc: dict[str, Any]) -> dict[str, Any]:
    """从索引文档统一构造搜索结果 dict。"""
    return {
        'id': doc.get('id'),
        'uid': doc.get('uid') or f"{doc.get('type', TYPE_ARTICLE)}:{doc.get('id')}",
        'type': doc.get('type') or TYPE_ARTICLE,
        'title': doc.get('title', ''),
        'summary': doc.get('summary', ''),
        'column_id': doc.get('column_id'),
        'column_name': doc.get('column_name', ''),
        'column_slug': doc.get('column_slug', ''),
        'published_at': doc.get('published_at'),
        'url': None,  # 由视图层生成
    }
