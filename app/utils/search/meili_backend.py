"""Meilisearch 后端（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from flask import current_app

from ...extensions import db
from ...models.setting import Setting
from ...models.article import Article
from ...models.column import Column
from .base import SearchBackend
from .documents import (
    TYPE_ARTICLE,
    _build_doc, _index_locales, _search_locale, _provider_doc, _result_item,
)
from .providers import get_search_providers


# ============================================================
# Meilisearch 后端（可选，大型站点）
# ============================================================

class MeilisearchBackend(SearchBackend):
    """Meilisearch 全文搜索后端（需运行 Meilisearch 服务，按语言分索引）。"""

    INDEX_NAME = 'zhycms_articles'

    def _get_url(self) -> str:
        base = Setting.get('search_meili_url', '').rstrip('/')
        if not base:
            return 'http://127.0.0.1:7700'
        # v3.1.9 VULN-011：使用前再校验一次（防存量脏数据），非法则回退默认地址
        from ..url_safety import assert_http_url
        try:
            assert_http_url(base)
        except ValueError as e:
            current_app.logger.warning(
                'Meilisearch 地址非法，已回退默认 http://127.0.0.1:7700：%s', e)
            return 'http://127.0.0.1:7700'
        return base

    def _get_key(self) -> str:
        return Setting.get('search_meili_key', '')

    def _headers(self) -> dict[str, str]:
        key = self._get_key()
        return {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'} if key else {}

    def index_article(self, article: Article) -> None:
        import requests
        col = db.session.get(Column, article.column_id)
        for loc in _index_locales():
            doc = _build_doc(article, col, loc, meili=True)
            requests.put(
                f'{self._get_url()}/indexes/{self.INDEX_NAME}_{loc}/documents',
                json=[doc], headers=self._headers(), timeout=10
            )

    def unindex_article(self, article_id: int) -> None:
        self.unindex_object(TYPE_ARTICLE, article_id)

    def index_object(self, type_: str, obj_id: int) -> None:
        """索引/更新插件内容单条记录（写入全部语言索引）。"""
        import requests
        prov = get_search_providers().get(type_)
        if prov is None:
            return
        for loc in _index_locales():
            raw = prov.get_doc(obj_id, loc)
            if raw is None:
                self.unindex_object(type_, obj_id)
                continue
            doc = _provider_doc(prov, raw, meili=True)
            try:
                requests.put(
                    f'{self._get_url()}/indexes/{self.INDEX_NAME}_{loc}/documents',
                    json=[doc], headers=self._headers(), timeout=10
                )
            except Exception:
                current_app.logger.exception(
                    'Meili 索引 %s#%s 失败', type_, obj_id)

    def unindex_object(self, type_: str, obj_id: int) -> None:
        import requests
        from urllib.parse import quote
        uid = quote(f'{type_}:{obj_id}', safe='')
        for loc in _index_locales():
            try:
                requests.delete(
                    f'{self._get_url()}/indexes/{self.INDEX_NAME}_{loc}/documents/{uid}',
                    headers=self._headers(), timeout=10
                )
            except Exception as e:
                current_app.logger.warning(
                    'Meili 移除索引 %s#%s（%s）失败：%s', type_, obj_id, loc, e)

    def search(
        self,
        keyword: str,
        page: int = 1,
        per_page: int = 20,
        locale: str | None = None,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        import requests
        loc = _search_locale(locale)
        filters: list[str] = ['status = published', 'is_deleted = false']
        if site_id is not None:
            filters.append(f'site_id = {int(site_id)}')
        resp = requests.post(
            f'{self._get_url()}/indexes/{self.INDEX_NAME}_{loc}/search',
            json={
                'q': keyword,
                'page': page,
                'hitsPerPage': per_page,
                'filter': ' AND '.join(filters),
            },
            headers=self._headers(), timeout=10
        )
        resp.raise_for_status()
        data = resp.json()
        hits = data.get('hits', [])
        total = data.get('totalHits', len(hits))
        items = [_result_item(h) for h in hits]
        return items, total

    def rebuild_all(self) -> tuple[int, int]:
        import requests
        articles = Article.query.filter_by(is_deleted=False).all()
        providers = get_search_providers()
        indexed = 0
        for loc in _index_locales():
            index_name = f'{self.INDEX_NAME}_{loc}'
            # 创建索引（如不存在）；主键用 uid（文章/产品跨类型唯一）。
            # 注意：已存在且含文档的旧索引主键无法在线变更，需在 Meili 侧
            # 删除索引后重建，否则跨类型同 id 会互相覆盖（搜索仍可用）。
            try:
                requests.patch(
                    f'{self._get_url()}/indexes/{index_name}/settings/filterable-attributes',
                    json=['status', 'is_deleted', 'site_id'],
                    headers=self._headers(), timeout=10
                )
            except Exception as e:
                current_app.logger.warning('Meili 索引 %s 过滤字段设置失败：%s', index_name, e)
            try:
                requests.patch(
                    f'{self._get_url()}/indexes/{index_name}',
                    json={'primaryKey': 'uid'}, headers=self._headers(), timeout=10
                )
            except Exception as e:
                current_app.logger.warning('Meili 索引 %s 主键设置失败：%s', index_name, e)
            docs: list[dict[str, Any]] = []
            for a in articles:
                col = db.session.get(Column, a.column_id)
                docs.append(_build_doc(a, col, loc, meili=True))
            for prov in providers.values():
                try:
                    for raw in prov.iter_docs(loc):
                        docs.append(_provider_doc(prov, raw, meili=True))
                except Exception:
                    current_app.logger.exception(
                        'Meili 插件 %s 文档产出失败', prov.type)
            indexed += len(docs)
            # 分批发送（每批 1000）
            for i in range(0, len(docs), 1000):
                requests.put(
                    f'{self._get_url()}/indexes/{index_name}/documents',
                    json=docs[i:i + 1000], headers=self._headers(), timeout=30
                )
        return indexed, 0

    def health(self) -> tuple[bool, str]:
        try:
            import requests
            resp = requests.get(f'{self._get_url()}/health', timeout=5)
            locs = ', '.join(_index_locales())
            return resp.status_code == 200, f'Meilisearch: {self._get_url()}（索引语言: {locs}）'
        except Exception as e:
            return False, f'Meilisearch 不可达: {e}'
