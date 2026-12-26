"""后台短信验证插件数据模型。

  admin_sms_2fa_bindings  管理员手机号绑定（一个后台账号一条）
  admin_sms_2fa_codes     短信验证码（仅存哈希，含有效期/失败次数/频控）

后台账号体系是平台级的，两张表均不带 site_id。
"""
from __future__ import annotations

import hmac
from datetime import datetime

from flask import current_app

from app.extensions import db
from app.utils.crypto import hmac_hex


class AdminSms2FABinding(db.Model):
    """管理员手机号绑定（删除账号后由后台绑定页人工清理）。"""
    __tablename__ = 'admin_sms_2fa_bindings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20), nullable=False, default='')
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now,
                           nullable=False)


class AdminSms2FACode(db.Model):
    """后台登录短信验证码（仅存哈希值，不留存明文）。"""
    __tablename__ = 'admin_sms_2fa_codes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    fail_count = db.Column(db.Integer, default=0, nullable=False)  # 连续校验失败次数
    ip = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    @staticmethod
    def hash_code(phone: str, code: str) -> str:
        """使用服务端密钥计算 HMAC，避免数据库泄露后离线爆破验证码。"""
        secret = (current_app.config.get('ZHYCMS_ENC_KEY')
                  or current_app.config.get('SECRET_KEY') or '')
        return hmac_hex(secret, f'admin:{phone}:{code}')

    @property
    def is_expired(self) -> bool:
        return datetime.now() > self.expires_at

    @staticmethod
    def compare(hash_value: str, phone: str, code: str) -> bool:
        """常量时间比对验证码哈希。"""
        return hmac.compare_digest(hash_value, AdminSms2FACode.hash_code(phone, code))
