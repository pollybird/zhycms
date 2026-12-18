"""文件上传优化：上传记录 + 图片去重（基于内容 hash）。"""
from __future__ import annotations

from typing import Any

from datetime import datetime

from ..extensions import db


class UploadedFile(db.Model):
    """上传文件索引表：用于去重、图片压缩/缩略图关联、上传审计。"""
    __tablename__ = 'uploaded_files'

    id = db.Column(db.Integer, primary_key=True)
    # v3.2.2 站群：上传记录按站点隔离（去重与物理路径均按站）
    site_id = db.Column(db.Integer, nullable=False, default=0,
                        server_default='0', index=True)
    original_name = db.Column(db.String(255))        # 原始文件名
    stored_name = db.Column(db.String(255), nullable=False)  # 存储相对路径/对象 key，如 uploads/article/20260101/uuid.jpg
    storage = db.Column(db.String(16), nullable=False, default='local',
                        server_default='local')       # 存储归属：local / aliyun / tencent / qiniu（v2.4）
    url = db.Column(db.String(512))                   # 可访问 URL
    file_size = db.Column(db.Integer, default=0)      # 原始大小（字节）
    compressed_size = db.Column(db.Integer, default=0)  # 压缩后大小（字节，0=未压缩）
    mime_type = db.Column(db.String(128))             # MIME 类型二次校验结果
    ext = db.Column(db.String(32))                    # 后缀（小写，不含点）
    content_hash = db.Column(db.String(64), index=True)   # SHA-256，用于去重
    kind = db.Column(db.String(16))                   # image/file/document
    width = db.Column(db.Integer)                     # 图片宽
    height = db.Column(db.Integer)                    # 图片高
    thumb_url = db.Column(db.String(512))             # 缩略图 URL
    thumb_path = db.Column(db.String(255))            # 缩略图相对路径

    uploader_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    ref_count = db.Column(db.Integer, default=1, nullable=False)  # 引用计数（同内容去重）

    uploader = db.relationship('User', backref=db.backref('uploaded_files', lazy='dynamic'))

    __table_args__ = (
        db.Index('ix_uploaded_file_site_hash', 'site_id', 'content_hash'),
    )

    @classmethod
    def find_by_hash(cls, content_hash: str, site_id: int | None = None) -> Any:
        """按内容 hash 查找（缺省限当前站点，避免跨站复用他站文件）。"""
        if site_id is None:
            from ..sites import current_site_id
            site_id = current_site_id()
        return cls.query.filter_by(
            content_hash=content_hash, site_id=site_id).first()

    @classmethod
    def find_by_url(cls, url: str, site_id: int | None = None) -> Any:
        """按 URL 查找（缺省限当前站点）。"""
        if site_id is None:
            from ..sites import current_site_id
            site_id = current_site_id()
        return cls.query.filter_by(url=url, site_id=site_id).first()
