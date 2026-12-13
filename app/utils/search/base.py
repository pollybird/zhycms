"""搜索后端抽象基类（v3.3.6 自 app/utils/search.py 拆出）。"""


# ============================================================
# 后端基类
# ============================================================

class SearchBackend:
    """搜索后端抽象基类。"""

    def index_article(self, article):
        """索引/更新单篇文章（写入全部语言索引）。"""
        raise NotImplementedError

    def unindex_article(self, article_id):
        """从全部语言索引中移除文章。"""
        raise NotImplementedError

    def index_object(self, type_, obj_id):
        """索引/更新插件内容单条记录（默认空实现，索引型后端覆写）。"""
        pass

    def unindex_object(self, type_, obj_id):
        """从全部语言索引中移除插件内容单条记录。"""
        pass

    def search(self, keyword, page=1, per_page=20, locale=None, site_id=None):
        """搜索，返回 (items, total)。
        items: [{id, uid, type, title, summary, column_id, column_name, published_at}]
        v3.2.0：site_id 非 None 时仅返回该站点内容。
        """
        raise NotImplementedError

    def rebuild_all(self):
        """重建全部索引（全部语言）。返回 (indexed_count, error_count)。"""
        raise NotImplementedError

    def health(self):
        """健康检查，返回 (ok: bool, message: str)。"""
        raise NotImplementedError

