"""搜索后端抽象基类（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

from typing import Any


# ============================================================
# 后端基类
# ============================================================

class SearchBackend:
    """搜索后端抽象基类。"""

    def index_article(self, article: Any) -> None:
        """索引/更新单篇文章（写入全部语言索引）。"""
        raise NotImplementedError

    def unindex_article(self, article_id: int) -> None:
        """从全部语言索引中移除文章。"""
        raise NotImplementedError

    def index_object(self, type_: str, obj_id: int) -> None:
        """索引/更新插件内容单条记录（默认空实现，索引型后端覆写）。"""
        pass

    def unindex_object(self, type_: str, obj_id: int) -> None:
        """从全部语言索引中移除插件内容单条记录。"""
        pass

    def search(
        self,
        keyword: str,
        page: int = 1,
        per_page: int = 20,
        locale: str | None = None,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """搜索，返回 (items, total)。
        items: [{id, uid, type, title, summary, column_id, column_name, published_at}]
        v3.2.0：site_id 非 None 时仅返回该站点内容。
        """
        raise NotImplementedError

    def rebuild_all(self) -> tuple[int, int]:
        """重建全部索引（全部语言）。返回 (indexed_count, error_count)。"""
        raise NotImplementedError

    def health(self) -> tuple[bool, str]:
        """健康检查，返回 (ok: bool, message: str)。"""
        raise NotImplementedError

