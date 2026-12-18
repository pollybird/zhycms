"""后端工厂与公共 API（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

import os
import json
import threading
from datetime import datetime
from typing import Any, cast

from flask import current_app, g

from ...constants import Search as _S
from ...extensions import db
from ...models.setting import Setting
from ...models.article import Article
from .base import SearchBackend
from .documents import TYPE_ARTICLE, _get_index_root
from .providers import get_search_providers


def _pkg() -> Any:
    """包级命名空间：测试通过替换包属性注入隔离路径/慢任务。"""
    from app.utils import search as _pkg_mod
    return _pkg_mod
from .sql_like import SqlLikeBackend
from .tantivy_backend import TantivyBackend
from .meili_backend import MeilisearchBackend


# ============================================================
# 后端工厂与公共 API
# ============================================================

def get_backend() -> SearchBackend:
    """根据 Setting 返回当前搜索后端（每请求缓存）。

    v3.1.4：无法识别的历史引擎值（如迁移未覆盖的残留 'whoosh'）
    回退 SQL LIKE 并告警，不抛异常——搜索始终可用。
    """
    if hasattr(g, '_search_backend'):
        return g._search_backend
    engine = Setting.get('search_engine', _S.DEFAULT_ENGINE)
    backend: SearchBackend
    if engine == _S.ENGINE_TANTIVY:
        backend = TantivyBackend()
    elif engine == _S.ENGINE_MEILI:
        backend = MeilisearchBackend()
    else:
        if engine != _S.ENGINE_SQL:
            current_app.logger.warning(
                '未知搜索引擎值 %r，回退 SQL LIKE（请检查迁移是否执行）', engine)
        backend = SqlLikeBackend()
    g._search_backend = backend
    return backend


def search_articles(
    keyword: str,
    page: int = 1,
    per_page: int = 20,
    locale: str | None = None,
    site_id: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """公共搜索 API：返回 (items, total)。
    后端故障时自动回退到 SQL LIKE。locale 为当前语言代码。
    v3.2.0：site_id 非 None 时仅检索该站点内容（前台按当前站点隔离）。

    兜底策略：索引后端（Tantivy/Meilisearch）零命中时，再用实时 SQL 查一次。
    索引可能未建立或陈旧（如升级到多语言版本后未点「重建索引」），导致
    按外文关键词检索时漏召回；SQL 直接查翻译表，始终为最新数据。
    """
    if not keyword or not keyword.strip():
        return [], 0
    backend = get_backend()
    kw = keyword.strip()
    sql_backend = SqlLikeBackend()
    if not isinstance(backend, SqlLikeBackend):
        try:
            items, total = backend.search(
                kw, page=page, per_page=per_page, locale=locale, site_id=site_id)
            if total > 0:
                return items, total
        except Exception as e:
            current_app.logger.warning('搜索后端 %s 故障，回退到 SQL LIKE: %s',
                                       type(backend).__name__, e)
            return sql_backend.search(
                kw, page=page, per_page=per_page, locale=locale, site_id=site_id)
        # 索引零命中：用实时 SQL 兜底（索引未建/陈旧场景）
        try:
            sql_items, sql_total = sql_backend.search(
                kw, page=page, per_page=per_page, locale=locale, site_id=site_id)
            if sql_total > 0:
                current_app.logger.info(
                    '索引后端零命中，SQL 兜底召回 %d 条（关键词 %s，locale=%s）',
                    sql_total, kw, locale)
                return sql_items, sql_total
        except Exception:
            current_app.logger.exception('SQL 兜底搜索失败')
        return items, total
    try:
        return sql_backend.search(
            kw, page=page, per_page=per_page, locale=locale, site_id=site_id)
    except Exception as e:
        current_app.logger.warning('SQL LIKE 搜索失败: %s', e)
        return [], 0


def reindex_article(article_id: int) -> None:
    """文章保存/更新后重新索引（写入全部语言索引）。"""
    if Setting.get('search_index_on_save') != 'on':
        return
    article = db.session.get(Article, article_id)
    if article is None or article.is_deleted:
        unindex_article(article_id)
        return
    backend = get_backend()
    try:
        backend.index_article(article)
    except Exception as e:
        current_app.logger.warning('索引文章 %s 失败: %s', article_id, e)


def unindex_article(article_id: int) -> None:
    """文章删除后从全部语言索引中移除。"""
    if Setting.get('search_index_on_save') != 'on':
        return
    backend = get_backend()
    try:
        backend.unindex_article(article_id)
    except Exception as e:
        current_app.logger.warning('移除索引 %s 失败: %s', article_id, e)


def reindex_object(type_: str, obj_id: int) -> None:
    """插件内容保存/更新后重新索引（写入全部语言索引）。

    提供者 get_doc 返回 None（下架/不可见）时自动从索引移除。
    """
    if Setting.get('search_index_on_save') != 'on':
        return
    backend = get_backend()
    try:
        backend.index_object(type_, obj_id)
    except Exception as e:
        current_app.logger.warning('索引 %s#%s 失败: %s', type_, obj_id, e)


def unindex_object(type_: str, obj_id: int) -> None:
    """插件内容删除/下架后从全部语言索引中移除。"""
    if Setting.get('search_index_on_save') != 'on':
        return
    backend = get_backend()
    try:
        backend.unindex_object(type_, obj_id)
    except Exception as e:
        current_app.logger.warning('移除索引 %s#%s 失败: %s', type_, obj_id, e)


def build_result_url(item: dict[str, Any]) -> str:
    """请求上下文中为搜索结果项生成详情 URL（按内容类型分发）。"""
    from flask import url_for
    type_ = item.get('type') or TYPE_ARTICLE
    if type_ != TYPE_ARTICLE:
        prov = get_search_providers().get(type_)
        if prov is not None:
            try:
                url = prov.build_url(item)
                if url:
                    return url
            except Exception:
                current_app.logger.exception(
                    '插件 %s 结果 URL 生成失败', type_)
    if item.get('column_slug') and item.get('id'):
        return url_for('frontend.article_detail',
                       slug=item['column_slug'], aid=item['id'])
    return '#'


def rebuild_all() -> tuple[int, int]:
    """重建全部索引（全部语言）。返回 (indexed_count, error_count)。"""
    backend = get_backend()
    return backend.rebuild_all()


# ============================================================
# 后台异步重建（v3.1.7）
# ============================================================

_REBUILD_STATUS_FILE = '.rebuild_status.json'
_REBUILD_LOCK_FILE = '.rebuild.lock'
# 状态字段默认值：保证模板 tojson / JSON 接口不会遇到缺失键
_REBUILD_STATUS_DEFAULTS = {
    'state': 'idle',
    'message': '',
    'started_at': None,
    'finished_at': None,
    'indexed': 0,
    'errors': 0,
}


def _rebuild_status_path() -> str:
    return os.path.join(_pkg()._get_index_root(), _REBUILD_STATUS_FILE)


def _write_rebuild_status(payload: dict[str, Any]) -> None:
    """原子写入重建状态文件（多 worker 共享读取）。"""
    path = _pkg()._rebuild_status_path()
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)


def get_rebuild_status() -> dict[str, Any]:
    """读取后台重建状态；从未执行过返回空闲状态。

    始终返回完整字段（缺失键用默认值补齐），避免模板 tojson 收到
    Jinja Undefined 而抛 TypeError，也保证轮询接口的 JSON 结构稳定。
    """
    try:
        with open(_pkg()._rebuild_status_path(), encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            status = dict(_REBUILD_STATUS_DEFAULTS)
            status.update(data)
            return status
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        current_app.logger.warning('读取索引重建状态失败：%s', e)
    return dict(_REBUILD_STATUS_DEFAULTS)


def _reindex_changed_since(started: datetime) -> int:
    """重建完成后补索引：重建期间被修改/删除的文章按 id 再同步一次。

    重建开始时取的是数据库快照，快照之后的增量写入可能因目录被清空而
    丢失，这里按 updated_at 兜底补齐。返回补索引条数。
    """
    backend = get_backend()
    if isinstance(backend, SqlLikeBackend):
        return 0
    rows = Article.query.filter(Article.updated_at >= started).all()
    count = 0
    for a in rows:
        try:
            if a.is_deleted:
                backend.unindex_article(a.id)
            else:
                backend.index_article(a)
            count += 1
        except Exception as e:
            current_app.logger.warning('重建后补索引文章 %s 失败：%s', a.id, e)
    return count


def start_rebuild(app: Any = None) -> tuple[bool, str]:
    """后台线程重建全站索引，立即返回，不阻塞请求。

    返回 (started, message)。通过状态文件 + 锁文件实现多 worker 互斥，
    状态由 get_rebuild_status() 供页面轮询。
    """
    if app is None:
        app = cast(Any, current_app)._get_current_object()
    lock_path = os.path.join(_pkg()._get_index_root(), _REBUILD_LOCK_FILE)
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        return False, '已有重建任务正在后台执行，请稍后查看状态'

    started = datetime.now()
    _write_rebuild_status({
        'state': 'running',
        'started_at': started.isoformat(timespec='seconds'),
        'finished_at': None,
        'indexed': 0,
        'errors': 0,
        'message': '正在后台重建索引',
    })

    def _bg() -> None:
        with app.app_context():
            try:
                indexed, errors = _pkg().rebuild_all()
                caught = _reindex_changed_since(started)
                payload: dict[str, Any] = {
                    'state': 'success',
                    'started_at': started.isoformat(timespec='seconds'),
                    'finished_at': datetime.now().isoformat(timespec='seconds'),
                    'indexed': indexed + caught,
                    'errors': errors,
                    'message': f'重建完成：索引 {indexed + caught} 条，失败 {errors} 条',
                }
                _write_rebuild_status(payload)
                app.logger.info('[Search] 后台重建索引完成：%s', payload['message'])
            except Exception as e:
                app.logger.exception('[Search] 后台重建索引失败')
                _write_rebuild_status({
                    'state': 'failed',
                    'started_at': started.isoformat(timespec='seconds'),
                    'finished_at': datetime.now().isoformat(timespec='seconds'),
                    'indexed': 0,
                    'errors': 0,
                    'message': f'重建失败：{e}',
                })
            finally:
                try:
                    os.remove(lock_path)
                except OSError:
                    pass

    threading.Thread(target=_bg, daemon=True, name='search-rebuild').start()
    return True, '索引重建已在后台开始，可继续操作，页面会自动刷新进度'



def health() -> tuple[bool, str]:
    """搜索后端健康检查。"""
    backend = get_backend()
    return backend.health()
