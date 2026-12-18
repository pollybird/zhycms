"""全文搜索抽象层（v3.3.6 包化）。

三后端回退链：Tantivy → Meilisearch → SQL LIKE，通过 Setting 'search_engine'
选择引擎，运行时可切换。索引仅存储 uid/type/id，展示字段按 id 回库水合。

本文件为兼容导出层：外部继续 ``from app.utils.search import ...`` 即可。
实现按职责拆分为：
  documents        索引文档构造与多语言辅助（依赖最底层）
  providers        插件搜索内容提供者协议
  base             后端抽象基类
  sql_like         SQL LIKE 回退后端
  tantivy_backend  Tantivy 后端（默认推荐）
  meili_backend    Meilisearch 后端
  api              后端工厂与公共 API

包级单点真源（测试/运维通过替换包属性注入，子模块一律经包属性访问）：
  _get_index_root       索引根目录（conftest 隔离到临时目录）
  _tantivy_indexes      Tantivy 索引单例缓存（测试整体重置）
  rebuild_all           全量重建（后台任务测试 patch 为慢函数）
  _rebuild_status_path  重建状态文件路径
"""
from __future__ import annotations

from typing import Any

from . import documents as _documents
from .documents import (
    TYPE_ARTICLE, _strip_html, _get_index_dir, _index_locales, _search_locale,
    _localized_text, _build_doc, _provider_doc, _result_item,
)
from .providers import SearchProvider, get_search_providers
from .base import SearchBackend
from .sql_like import SqlLikeBackend
from .tantivy_backend import (
    TantivyBackend, index_needs_rebuild,
    _get_tantivy_schema, _get_tantivy_index, _to_tantivy_doc,
    _schema_marker_path,
)
from .meili_backend import MeilisearchBackend
from . import api as _api
from .api import (
    get_backend, search_articles, reindex_article, unindex_article,
    reindex_object, unindex_object, build_result_url, rebuild_all,
    get_rebuild_status, start_rebuild, health,
)

# 默认实现指向子模块；被替换时仅修改包属性即可全局生效
_get_index_root = _documents._get_index_root
_tantivy_indexes: dict[str, Any] = {}
_rebuild_status_path = _api._rebuild_status_path

__all__ = [
    'TYPE_ARTICLE', 'SearchProvider', 'get_search_providers',
    'SearchBackend', 'SqlLikeBackend', 'TantivyBackend', 'MeilisearchBackend',
    'index_needs_rebuild', 'get_backend', 'search_articles',
    'reindex_article', 'unindex_article', 'reindex_object', 'unindex_object',
    'build_result_url', 'rebuild_all', 'get_rebuild_status', 'start_rebuild',
    'health',
]
