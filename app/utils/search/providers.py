"""插件搜索内容提供者协议（v3.3.6 自 app/utils/search.py 拆出）。"""
from __future__ import annotations

from typing import Any, Iterator, cast

from flask import current_app


# ============================================================
# 插件搜索内容提供者协议
# ============================================================

class SearchProvider:
    """插件搜索内容提供者基类（插件按需子类化并经 get_search_provider 暴露）。

    用于把插件自有的前台公开内容（如产品）纳入全站搜索。约定：
      - type             内容类型标识，全局唯一（如 'product'），作为 uid 前缀
      - iter_docs(loc)   重建索引时产出该语言下全部可见文档 dict
      - get_doc(id, loc) 单条文档（保存时实时索引用）；不可见/不存在返回 None
      - sql_search(kw, loc, page, per_page)  SQL 兜底检索，返回 (items, total)
      - build_url(item)  请求上下文中为结果项生成详情 URL
    文档 dict 字段：id, title, summary, content(可含 HTML), column_id,
    column_name, column_slug, published_at(datetime)。
    结果 item 字段同 SqlLikeBackend 返回（需含 id/type/title/column_slug 等）。
    """

    type = ''

    def iter_docs(self, locale: str) -> Iterator[dict[str, Any]]:
        return iter(())

    def get_doc(self, obj_id: int, locale: str) -> dict[str, Any] | None:
        return None

    def sql_search(
        self,
        keyword: str,
        locale: str,
        page: int = 1,
        per_page: int = 20,
        site_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """SQL 兜底检索。site_id 为 None 表示不限站点（含旧版插件兼容）。"""
        return [], 0

    def build_url(self, item: dict[str, Any]) -> str:
        return '#'


def get_search_providers() -> dict[str, SearchProvider]:
    """收集启用插件的搜索提供者，返回 {type: provider}。

    每次调用遍历插件注册表（量小，开销可忽略）；单个插件异常静默跳过。
    """
    providers: dict[str, SearchProvider] = {}
    try:
        from ...plugin_system import _registry, enabled_slugs
        enabled = set(enabled_slugs())
        for rec in _registry:
            if rec.slug not in enabled or rec.instance is None:
                continue
            prov: Any
            try:
                prov = rec.instance.get_search_provider()
            except Exception:
                current_app.logger.exception(
                    '插件 %s 搜索提供者初始化失败', rec.slug)
                prov = None
            if prov is not None and cast(bool, getattr(prov, 'type', '')):
                providers[prov.type] = prov
    except Exception as e:
        # 插件隔离：插件注册表不可用时降级为「无插件内容」，不影响内置搜索
        current_app.logger.warning('读取插件搜索提供者失败，跳过插件内容：%s', e)
    return providers
