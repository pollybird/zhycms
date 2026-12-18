from __future__ import annotations

from typing import Any

from datetime import datetime

from ..extensions import db


class Column(db.Model):
    """栏目：三种类型 page/list/link，树形结构。

    type: page=单页栏目, list=列表栏目, link=链接栏目
    parent_mode: first_child=跳转第一个子栏目, list_children=展示子栏目列表
    """
    __tablename__ = 'columns'

    id = db.Column(db.Integer, primary_key=True)
    # 站群模式：栏目归属站点（slug 站点内唯一）
    site_id = db.Column(db.Integer, nullable=False, default=0, server_default='0', index=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(100), nullable=False, index=True)
    parent_id = db.Column(db.Integer, db.ForeignKey('columns.id'), nullable=True, index=True)
    type = db.Column(db.String(16), default='page', nullable=False)  # page/list/link
    summary = db.Column(db.Text)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    is_enabled = db.Column(db.Boolean, default=True, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)

    # 前台访问范围：False=所有访客可见；True=仅登录的前台会员可见
    # （由 member 前台用户插件解释；插件未启用时不产生限制）
    member_only = db.Column(db.Boolean, default=False, nullable=False)

    # 单页内容（仅 type=page 且为叶子栏目时使用）
    page_content = db.Column(db.Text)
    # v3.1.5：Markdown 双写（page_content 始终是 HTML，page_content_md 存原文）
    page_content_md = db.Column(db.Text)
    page_content_format = db.Column(db.String(16), default='html', nullable=False)

    # 列表栏目：每页条数
    page_size = db.Column(db.Integer, default=10)

    # 链接栏目
    link_url = db.Column(db.String(255))
    link_target = db.Column(db.String(16), default='_self')  # _self / _blank

    # 父栏目前台访问模式
    parent_mode = db.Column(db.String(16), default='first_child')  # first_child / list_children

    # 模板选择（留空则使用默认模板）
    # list 类型栏目：list_template=列表页模板，detail_template=文章详情页模板
    # page 类型栏目：page_template=单页模板
    list_template = db.Column(db.String(64))
    detail_template = db.Column(db.String(64))
    page_template = db.Column(db.String(64))

    # SEO
    seo_title = db.Column(db.String(255))
    seo_keywords = db.Column(db.String(255))
    seo_description = db.Column(db.String(500))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    # 站群模式：同一 slug 可在不同站点复用
    __table_args__ = (
        db.UniqueConstraint('site_id', 'slug', name='uq_column_site_slug'),
    )

    parent = db.relationship(
        'Column', remote_side=[id], backref=db.backref('children', lazy='dynamic')
    )
    fields = db.relationship(
        'ColumnField', backref='column', lazy='dynamic',
        cascade='all, delete-orphan'
    )
    # v2.5.0：多语言翻译（非默认语言的 name/summary/page_content/seo_* 存于此）
    translations = db.relationship(
        'ColumnTranslation', backref='column',
        cascade='all, delete-orphan', lazy='selectin'
    )

    @property
    def is_parent(self) -> bool:
        """是否为父栏目（有未删除的子栏目）。"""
        return self.children.filter_by(is_deleted=False).count() > 0

    @property
    def is_leaf(self) -> bool:
        return not self.is_parent

    @property
    def can_have_content(self) -> bool:
        """是否可添加自有内容：必须是叶子栏目，且类型为 page 或 list。"""
        return self.is_leaf and self.type in ('page', 'list')

    def get_field_value(self, field_id: int) -> str:
        """取本栏目自身某自定义字段的值（仅单页栏目使用）。

        与 Article.get_field_value 对称：单页栏目的字段值存于 ColumnFieldValue。
        """
        for v in self.field_values:
            if v.field_id == field_id:
                return v.value
        return ''

    @classmethod
    def get_tree(cls, enabled_only: bool = False, include_deleted: bool = False,
                 site_id: int | None = None) -> list[Any]:
        """返回排好序的栏目列表（按 parent_id + sort_order + created_at 倒序）。

        站群模式：默认仅返回当前站点栏目（默认站点 0 与现网行为一致）。
        """
        if site_id is None:
            from ..sites import current_site_id
            site_id = current_site_id()
        query = cls.query.filter_by(site_id=site_id)
        if not include_deleted:
            query = query.filter_by(is_deleted=False)
        if enabled_only:
            query = query.filter_by(is_enabled=True)
        columns = query.order_by(cls.parent_id.asc(), cls.sort_order.desc(), cls.created_at.desc()).all()
        return columns

    # v3.1.3 M9（GitCode issue #3）：请求级栏目树缓存（g）
    _TREE_CACHE_KEYS = ('_col_tree_True', '_col_tree_False')

    @classmethod
    def get_tree_cached(cls, enabled_only: bool = True) -> list[Any]:
        """请求级缓存栏目树：同一请求内（导航 + 上下文处理器叠加）只查一次 DB。

        无应用上下文时回退 get_tree()；栏目 CRUD 后由 service 层调用
        invalidate_tree_cache() 失效当前请求，多 worker 无一致性问题。
        """
        from flask import g, has_app_context
        from ..sites import current_site_id
        if not has_app_context():
            return cls.get_tree(enabled_only=enabled_only)
        sid = current_site_id()
        key = f'_col_tree_{sid}_{bool(enabled_only)}'
        cached = g.get(key)
        if cached is None:
            cached = cls.get_tree(enabled_only=enabled_only, site_id=sid)
            setattr(g, key, cached)
        return cached

    @classmethod
    def invalidate_tree_cache(cls) -> None:
        """失效当前请求的栏目树缓存（栏目增删改后调用）。"""
        from flask import g, has_app_context
        if has_app_context():
            for k in [k for k in g if k.startswith('_col_tree_')]:
                g.pop(k, None)

    @classmethod
    def build_nested(cls, columns: list[Any], parent_id: int | None = None) -> list[dict[str, Any]]:
        """构建嵌套树。"""
        result = []
        for col in columns:
            if col.parent_id == parent_id:
                children = cls.build_nested(columns, col.id)
                result.append({'node': col, 'children': children})
        return result

    def get_descendant_ids(self) -> list[int]:
        """获取所有后代栏目 id（用于校验循环引用）。"""
        ids = []
        stack = [self.id]
        while stack:
            current = stack.pop()
            children_ids = [
                c.id for c in Column.query.filter_by(parent_id=current, is_deleted=False).all()
            ]
            for cid in children_ids:
                if cid not in ids:
                    ids.append(cid)
                    stack.append(cid)
        return ids

    def __repr__(self) -> str:
        return f'<Column {self.slug}>'


class ColumnField(db.Model):
    """栏目自定义字段配置。"""
    __tablename__ = 'column_fields'

    id = db.Column(db.Integer, primary_key=True)
    column_id = db.Column(db.Integer, db.ForeignKey('columns.id'), nullable=False, index=True)
    label = db.Column(db.String(100), nullable=False)
    field_key = db.Column(db.String(100), nullable=False)
    field_type = db.Column(db.String(32), nullable=False)  # text/textarea/richtext/image/url/number/file
    is_required = db.Column(db.Boolean, default=False, nullable=False)
    is_frontend_visible = db.Column(db.Boolean, default=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)

    # 文件上传字段额外配置
    allowed_exts = db.Column(db.String(255))  # 逗号分隔，如 pdf,doc,docx
    max_size = db.Column(db.Integer)  # 单位字节

    # 默认值
    default_value = db.Column(db.Text)

    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (db.UniqueConstraint('column_id', 'field_key', name='uq_column_field_key'),)


class ColumnFieldValue(db.Model):
    """栏目自身自定义字段值（仅叶子栏目自身）。"""
    __tablename__ = 'column_field_values'

    id = db.Column(db.Integer, primary_key=True)
    column_id = db.Column(db.Integer, db.ForeignKey('columns.id'), nullable=False, index=True)
    field_id = db.Column(db.Integer, db.ForeignKey('column_fields.id'), nullable=False)
    value = db.Column(db.Text)

    field = db.relationship('ColumnField')
    column = db.relationship('Column', backref=db.backref('field_values', cascade='all, delete-orphan'))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (db.UniqueConstraint('column_id', 'field_id', name='uq_column_field_value'),)


class ColumnTranslation(db.Model):
    """栏目多语言翻译（v2.5.0）。

    主表 columns 存默认语言内容；非默认语言的 name/summary/page_content/seo_*
    存于此表。查不到对应 locale 的翻译时 fallback 到主表默认语言字段。
    slug 不翻译，保持 URL 稳定。
    """
    __tablename__ = 'column_translations'

    id = db.Column(db.Integer, primary_key=True)
    column_id = db.Column(db.Integer, db.ForeignKey('columns.id', ondelete='CASCADE'), nullable=False, index=True)
    locale = db.Column(db.String(10), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    summary = db.Column(db.Text)
    page_content = db.Column(db.Text)
    # v3.1.5：Markdown 双写
    page_content_md = db.Column(db.Text)
    page_content_format = db.Column(db.String(16), default='html', nullable=False)
    seo_title = db.Column(db.String(255))
    seo_keywords = db.Column(db.String(255))
    seo_description = db.Column(db.String(500))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        db.UniqueConstraint('column_id', 'locale', name='uq_column_locale'),
        db.Index('ix_column_trans_locale', 'locale'),
    )
