from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import logging

from ..extensions import db
from .workflow import STATUS_DRAFT, STATUS_PUBLISHED, STATUSES_ENABLED

logger = logging.getLogger(__name__)


class Article(db.Model):
    """列表栏目下的文章（含工作流四状态）。"""
    __tablename__ = 'articles'

    # v3.4.1：前台列表分页固定以 site_id + column_id + status + is_deleted 过滤、
    # sort_order/published_at 排序，仅有单列索引时大表会退化为 filesort + 回表。
    __table_args__ = (
        db.Index('ix_articles_list_query', 'site_id', 'column_id', 'status',
                 'is_deleted', 'sort_order', 'published_at'),
    )

    id = db.Column(db.Integer, primary_key=True)
    # 站群模式：冗余站点维度（由所属栏目同步，便于免 join 快速过滤）
    site_id = db.Column(db.Integer, nullable=False, default=0, server_default='0', index=True)
    column_id = db.Column(db.Integer, db.ForeignKey('columns.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    summary = db.Column(db.Text)
    cover = db.Column(db.String(255))
    content = db.Column(db.Text)
    # v3.1.5：Markdown 双写（content 始终是 HTML，content_md 存原文供编辑回填）
    content_md = db.Column(db.Text)
    content_format = db.Column(db.String(16), default='html', nullable=False)
    author = db.Column(db.String(64))
    source = db.Column(db.String(128))
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    # 兼容原字段：is_enabled 与新 status 联动；STATUS_PUBLISHED → True，其余 False
    is_enabled = db.Column(db.Boolean, default=True, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    viewed = db.Column(db.Integer, default=0, nullable=False)

    seo_title = db.Column(db.String(255))
    seo_keywords = db.Column(db.String(255))
    seo_description = db.Column(db.String(500))

    # 模块3：内容发布工作流
    status = db.Column(db.String(16), default=STATUS_PUBLISHED, nullable=False, index=True)
    reject_reason = db.Column(db.String(500))       # 审核驳回原因（最近一次）
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))  # 最近一次审核人
    reviewed_at = db.Column(db.DateTime)            # 最近一次审核时间
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))   # 创建人
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'))   # 最近编辑人

    published_at = db.Column(db.DateTime, default=datetime.now)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    column = db.relationship('Column', backref=db.backref('articles', lazy='dynamic'))
    # v3.4.1：原 lazy='joined' 会让每次查询文章都 LEFT JOIN 字段值表，
    # 列表分页因此行数放大并带出大文本。改为按需加载，详情页显式 selectinload。
    field_values = db.relationship(
        'ArticleFieldValue', backref='article',
        cascade='all, delete-orphan', lazy='select'
    )
    # v2.5.0：多语言翻译（非默认语言的 title/summary/content/seo_* 存于此）
    translations = db.relationship(
        'ArticleTranslation', backref='article',
        cascade='all, delete-orphan', lazy='selectin'
    )

    # 外键关联的用户对象（避免与 creator 等同名冲突，用外键字段+显式 relationship）
    reviewer = db.relationship('User', foreign_keys=[reviewed_by])
    creator = db.relationship('User', foreign_keys=[created_by])
    updater = db.relationship('User', foreign_keys=[updated_by])

    def get_field_value(self, field_id: int) -> str:
        for v in cast(list[Any], self.field_values):
            if v.field_id == field_id:
                return v.value
        return ''

    # ===== status <-> is_enabled 同步工具 =====
    def sync_enabled_from_status(self) -> None:
        """根据 status 更新 is_enabled，保证前后台原有 is_enabled 查询仍可用。"""
        self.is_enabled = self.status in STATUSES_ENABLED

    @classmethod
    def ensure_status_column(cls) -> None:
        """兼容旧数据：迁移时，is_enabled=True 的文章置为 published，否则置为 draft。

        在首次运行 / 表创建后调用，避免历史数据 status 为空。
        """
        from sqlalchemy import text
        try:
            # 注意 OR/AND 优先级：必须用括号把 (status IS NULL OR status = '') 包起来，
            # 否则 is_enabled=0 且 status 为空的旧文章会被第一句误置为 published。
            # 布尔值以参数绑定写入，避免 PostgreSQL 报 boolean = integer
            db.session.execute(text(
                "UPDATE articles SET status = :pub "
                "WHERE (status IS NULL OR status = '') AND is_enabled = :enabled"
            ).bindparams(pub=STATUS_PUBLISHED, enabled=True))
            db.session.execute(text(
                "UPDATE articles SET status = :draft "
                "WHERE (status IS NULL OR status = '') AND is_enabled = :enabled"
            ).bindparams(draft=STATUS_DRAFT, enabled=False))
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.warning('旧文章状态补全失败，已回滚：%s', e)


class ArticleFieldValue(db.Model):
    """文章自定义字段值（继承栏目字段）。"""
    __tablename__ = 'article_field_values'

    id = db.Column(db.Integer, primary_key=True)
    article_id = db.Column(db.Integer, db.ForeignKey('articles.id'), nullable=False, index=True)
    field_id = db.Column(db.Integer, db.ForeignKey('column_fields.id'), nullable=False)
    value = db.Column(db.Text)

    field = db.relationship('ColumnField')

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        db.UniqueConstraint('article_id', 'field_id', name='uq_article_field_value'),
    )


class ArticleTranslation(db.Model):
    """文章多语言翻译（v2.5.0）。

    主表 articles 存默认语言内容；非默认语言的 title/summary/content/seo_*
    存于此表。查不到对应 locale 的翻译时 fallback 到主表默认语言字段。
    """
    __tablename__ = 'article_translations'

    id = db.Column(db.Integer, primary_key=True)
    article_id = db.Column(db.Integer, db.ForeignKey('articles.id', ondelete='CASCADE'), nullable=False, index=True)
    locale = db.Column(db.String(10), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    summary = db.Column(db.Text)
    content = db.Column(db.Text)
    # v3.1.5：Markdown 双写
    content_md = db.Column(db.Text)
    content_format = db.Column(db.String(16), default='html', nullable=False)
    seo_title = db.Column(db.String(255))
    seo_keywords = db.Column(db.String(255))
    seo_description = db.Column(db.String(500))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        db.UniqueConstraint('article_id', 'locale', name='uq_article_locale'),
        db.Index('ix_article_trans_locale', 'locale'),
    )
