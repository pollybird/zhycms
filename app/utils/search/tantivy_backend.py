"""Tantivy 后端（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

import os
import json
from datetime import datetime
from typing import Any, Callable

from flask import current_app

from ...extensions import db
from ...models.article import Article, STATUS_PUBLISHED
from ...models.column import Column
from ..tokenizer import tokenize
from .base import SearchBackend
from .documents import (
    TYPE_ARTICLE,
    _get_index_root, _get_index_dir, _index_locales, _search_locale,
    _localized_text, _build_doc, _provider_doc,
)
from .providers import get_search_providers


# ============================================================
# Tantivy 后端（主推荐，v3.1.4 起）
# ============================================================

# {locale: Index} 单例缓存存放于包级 app.utils.search._tantivy_indexes，
# 供测试整体重置；本模块一律通过 _index_cache() 访问，避免引用断开。
def _index_cache() -> dict[str, Any]:
    from app.utils import search as _pkg
    return _pkg._tantivy_indexes
_tantivy_schema: Any = None

# v3.2.0 站群：schema 版本标记（新增 site_id 字段）。标记不一致视为索引陈旧，
# 启动自检时触发后台重建，避免旧 schema 索引读取异常。
_SCHEMA_VERSION = '2'


def _schema_marker_path(index_dir: str) -> str:
    return os.path.join(index_dir, '.schema_version')


def index_needs_rebuild() -> bool:
    """索引缺失或 schema 版本陈旧时返回 True（供启动自检使用）。"""
    from ..i18n_content import get_default_locale
    index_dir = _get_index_dir(get_default_locale())
    if not os.path.exists(os.path.join(index_dir, 'meta.json')):
        return True
    try:
        with open(_schema_marker_path(index_dir), 'r', encoding='utf-8') as f:
            return f.read().strip() != _SCHEMA_VERSION
    except OSError:
        return True


_WRITER_HEAP = 50_000_000  # tantivy writer 堆内存（50MB 默认值，CMS 量级充裕）


def _get_tantivy_schema() -> Any:
    """返回 Tantivy 索引 schema（惰性构建，进程级缓存）。

    仅 uid/type/id 存储（stored），展示字段不入索引——检索命中后按 id
    回库水合，保证结果展示始终为实时数据且不含分词中间形态。
    """
    global _tantivy_schema
    if _tantivy_schema is None:
        import tantivy
        sb = tantivy.SchemaBuilder()
        sb.add_text_field('uid', stored=True, tokenizer_name='raw')
        sb.add_text_field('type', stored=True, tokenizer_name='raw')
        sb.add_unsigned_field('id', stored=True)
        sb.add_text_field('title')       # 仅索引（tokenize 后写入）
        sb.add_text_field('content')     # 仅索引
        sb.add_text_field('summary')     # 仅索引
        sb.add_text_field('status', tokenizer_name='raw')  # 仅过滤
        # v3.2.0 站群：站点维度仅索引/存储，检索时按 site_id 过滤
        # 注：用有符号整数（i64）而非 unsigned——tantivy-py 的 Document
        # 构造对 u64 字段要求显式无符号类型，i64 可同时存站点 id 并支持过滤
        sb.add_integer_field('site_id', stored=True, indexed=True)
        _tantivy_schema = sb.build()
    return _tantivy_schema


def _get_tantivy_index(locale: str, create: bool = False) -> Any:
    """获取指定语言的 Tantivy 索引（单例）。

    create=False 且索引不存在时返回 None（供搜索回退判断）。
    目录存在但无 tantivy meta.json（如旧 Whoosh 残壳）：create=True 时
    清空重建，create=False 时视为无索引返回 None。
    """
    if locale in _index_cache():
        return _index_cache()[locale]
    import tantivy
    index_dir = _get_index_dir(locale)
    has_index = os.path.exists(os.path.join(index_dir, 'meta.json'))
    if has_index:
        # v3.2.0：schema 版本不符（如新增 site_id）视为陈旧索引
        try:
            with open(_schema_marker_path(index_dir), 'r', encoding='utf-8') as f:
                stale = f.read().strip() != _SCHEMA_VERSION
        except OSError:
            stale = True
        if stale:
            has_index = False
    if not has_index:
        if not create:
            return None
        import shutil
        shutil.rmtree(index_dir, ignore_errors=True)
        os.makedirs(index_dir, exist_ok=True)
    idx = tantivy.Index(_get_tantivy_schema(), path=index_dir)
    if not has_index:
        try:
            with open(_schema_marker_path(index_dir), 'w', encoding='utf-8') as f:
                f.write(_SCHEMA_VERSION)
        except OSError:
            pass
    _index_cache()[locale] = idx
    return idx


def _to_tantivy_doc(doc: dict[str, Any]) -> Any:
    """把 _build_doc/_provider_doc 产出的 dict 转为 tantivy.Document。

    文本字段经 tokenize() 预分词（pkuseg）；日期保持 datetime。
    """
    import tantivy
    return tantivy.Document(
        uid=doc['uid'],
        type=doc['type'],
        id=int(doc.get('id') or 0),
        title=tokenize(doc.get('title') or ''),
        content=tokenize(doc.get('content') or ''),
        summary=tokenize(doc.get('summary') or ''),
        status=doc.get('status') or STATUS_PUBLISHED,
        site_id=int(doc.get('site_id') or 0),
    )


class TantivyBackend(SearchBackend):
    """Tantivy 全文搜索后端（Rust 内核 + pkuseg 中文预分词，按语言分索引）。"""

    # ---------- 写入 ----------

    def _write_doc(self, uid: str, doc_factory: Callable[[str], Any]) -> None:
        """单文档"写前删 + 新增"（模拟 Whoosh update_document）。

        doc_factory: 返回 tantivy.Document 或 None（None 表示仅删除）。
        writer 随方法返回释放（锁随引用计数回收），锁冲突按现状告警不中断。
        """
        for loc in _index_locales():
            index = _get_tantivy_index(loc, create=True)
            writer = index.writer(heap_size=_WRITER_HEAP, num_threads=1)
            try:
                writer.delete_documents_by_term('uid', uid)
                doc = doc_factory(loc)
                if doc is not None:
                    writer.add_document(doc)
                writer.commit()
            except Exception:
                writer.rollback()
                raise
            finally:
                # tantivy writer 持有目录锁，依赖 GC 回收在包化后的对象图下
                # 并不可靠，显式删除引用确保锁立即释放
                del writer
            index.reload()

    def index_article(self, article: Article) -> None:
        col = db.session.get(Column, article.column_id)
        uid = f'{TYPE_ARTICLE}:{article.id}'
        self._write_doc(uid, lambda loc: _to_tantivy_doc(_build_doc(article, col, loc)))

    def unindex_article(self, article_id: int) -> None:
        self.unindex_object(TYPE_ARTICLE, article_id)

    def index_object(self, type_: str, obj_id: int) -> None:
        """索引/更新插件内容单条记录（写入全部语言索引）。"""
        prov = get_search_providers().get(type_)
        if prov is None:
            return
        uid = f'{type_}:{obj_id}'

        def factory(loc: str) -> Any:
            raw = prov.get_doc(obj_id, loc)
            return _to_tantivy_doc(_provider_doc(prov, raw)) if raw is not None else None

        self._write_doc(uid, factory)

    def unindex_object(self, type_: str, obj_id: int) -> None:
        uid = f'{type_}:{obj_id}'
        for loc in _index_locales():
            index = _get_tantivy_index(loc)
            if index is None:
                continue
            writer = index.writer(heap_size=_WRITER_HEAP, num_threads=1)
            try:
                writer.delete_documents_by_term('uid', uid)
                writer.commit()
            except Exception as e:
                writer.rollback()
                current_app.logger.warning('移除索引 %s 失败：%s', uid, e)
            finally:
                del writer
            index.reload()

    # ---------- 检索 ----------

    @staticmethod
    def _doc_first(doc: Any, field: str, default: Any = None) -> Any:
        """tantivy Document 字段取单值（绑定层一律返回列表）。"""
        values = doc[field]
        if not values:
            return default
        return values[0]

    def _hydrate(
        self,
        hits: list[tuple[Any, Any, Any]],
        loc: str,
        site_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """按 uid/type/id 回库水合展示字段（保持 tantivy 相关度顺序）。

        文章：一次 IN 查询取回、逐栏目缓存、t_field 按当前语言解析；
        插件内容：走提供者 get_doc（协议本身即按 locale 产出本地化字段）。
        v3.2.0：site_id 非 None 时二次过滤，杜绝跨站内容串出。
        """
        article_ids = [oid for _uid, type_, oid in hits if type_ == TYPE_ARTICLE]
        articles: dict[Any, Any] = {}
        if article_ids:
            for a in Article.query.filter(Article.id.in_(article_ids)).all():
                articles[a.id] = a
        providers = get_search_providers()
        columns: dict[Any, Any] = {}
        items: list[dict[str, Any]] = []
        for uid, type_, oid in hits:
            if type_ == TYPE_ARTICLE:
                a = articles.get(oid)
                if a is None:
                    continue  # 索引残影（刚删除未提交），跳过
                if site_id is not None and int(a.site_id or 0) != int(site_id):
                    continue
                if a.column_id not in columns:
                    columns[a.column_id] = db.session.get(Column, a.column_id)
                col = columns[a.column_id]
                fields = _localized_text(a, col, loc)
                items.append({
                    'id': a.id,
                    'uid': uid,
                    'type': TYPE_ARTICLE,
                    'title': fields['title'],
                    'summary': fields['summary'],
                    'column_id': a.column_id,
                    'column_name': fields['column_name'],
                    'column_slug': fields['column_slug'],
                    'published_at': a.published_at,
                    'url': None,
                })
            else:
                prov = providers.get(type_)
                raw = prov.get_doc(oid, loc) if prov is not None else None
                if raw is None:
                    continue
                if site_id is not None and int(raw.get('site_id') or 0) != int(site_id):
                    continue
                items.append({
                    'id': raw.get('id'),
                    'uid': uid,
                    'type': type_,
                    'title': raw.get('title') or '',
                    'summary': raw.get('summary') or '',
                    'column_id': raw.get('column_id'),
                    'column_name': raw.get('column_name') or '',
                    'column_slug': raw.get('column_slug') or '',
                    'published_at': raw.get('published_at'),
                    'url': None,
                })
        return items

    def search(
        self,
        keyword: str,
        page: int = 1,
        per_page: int = 20,
        locale: str | None = None,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        loc = _search_locale(locale)
        index = _get_tantivy_index(loc)
        if index is None:
            # 该语言索引尚未建立（如刚开启 i18n 未重建），回退默认语言索引
            default = _search_locale(None)
            if default != loc:
                index = _get_tantivy_index(default)
        if index is None:
            return [], 0
        tokenized = tokenize(keyword)
        if not tokenized:
            return [], 0
        # tokenize 已剥离标点并小写化（免疫查询语法/大写运算符），
        # 仍兜底 ValueError 防绑定层边界行为
        site_filter = f' AND site_id:{int(site_id)}' if site_id is not None else ''
        try:
            query = index.parse_query(
                f'({tokenized}) AND status:{STATUS_PUBLISHED}{site_filter}',
                ['title', 'content', 'summary'])
        except ValueError:
            return [], 0
        try:
            index.reload()  # 拾取其他进程/线程刚提交的写入
        except Exception as e:
            current_app.logger.warning('索引 reload 失败（继续用当前快照检索）：%s', e)
        searcher = index.searcher()
        offset = (page - 1) * per_page
        result = searcher.search(query, limit=per_page, offset=offset, count=True)
        hits: list[tuple[Any, Any, Any]] = []
        for _score, addr in result.hits:
            doc = searcher.doc(addr)
            hits.append((
                self._doc_first(doc, 'uid', ''),
                self._doc_first(doc, 'type', TYPE_ARTICLE),
                self._doc_first(doc, 'id', 0),
            ))
        return self._hydrate(hits, loc, site_id=site_id), result.count

    # ---------- 运维 ----------

    def rebuild_all(self) -> tuple[int, int]:
        import shutil
        # 重建：清空整个索引根目录（含旧 Whoosh 残壳与各语言子目录）
        from app.utils import search as _pkg_root
        root = _pkg_root._get_index_root()
        if os.path.isdir(root):
            shutil.rmtree(root)
        os.makedirs(root, exist_ok=True)
        from app.utils import search as _pkg
        _pkg._tantivy_indexes = {}

        articles = Article.query.filter_by(is_deleted=False).all()
        providers = get_search_providers()
        errors = 0
        indexed = 0
        for loc in _index_locales():
            index = _get_tantivy_index(loc, create=True)
            writer = index.writer(heap_size=_WRITER_HEAP, num_threads=1)
            try:
                for a in articles:
                    try:
                        col = db.session.get(Column, a.column_id)
                        writer.add_document(_to_tantivy_doc(_build_doc(a, col, loc)))
                        indexed += 1
                    except Exception as e:
                        errors += 1
                        current_app.logger.warning('索引文章 %s 失败（%s）：%s', a.id, loc, e)
                for prov in providers.values():
                    try:
                        for raw in prov.iter_docs(loc):
                            try:
                                writer.add_document(_to_tantivy_doc(_provider_doc(prov, raw)))
                                indexed += 1
                            except Exception as e:
                                errors += 1
                                current_app.logger.warning(
                                    '索引插件文档失败（%s/%s）：%s', prov.type, loc, e)
                    except Exception:
                        errors += 1
                        current_app.logger.exception(
                            '插件 %s 索引文档产出失败', prov.type)
                writer.commit()
            except Exception:
                writer.rollback()
                raise
            finally:
                del writer
            index.reload()
        return indexed, errors

    def health(self) -> tuple[bool, str]:
        try:
            parts: list[str] = []
            for loc in _index_locales():
                index = _get_tantivy_index(loc)
                count = 0
                if index is not None:
                    try:
                        index.reload()
                        count = index.searcher().num_docs
                    except Exception as e:
                        count = 0
                        current_app.logger.warning('读取索引 %s 文档数失败：%s', loc, e)
                parts.append(f'{loc}:{count}')
            return True, f'Tantivy 索引正常（{len(_index_locales())} 种语言，文档数 {", ".join(parts)}）'
        except Exception as e:
            return False, f'Tantivy 索引异常: {e}'
