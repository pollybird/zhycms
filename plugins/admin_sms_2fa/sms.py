"""后台登录短信验证码：下发（含频控）与校验，三种发送通道。

通道由后台「后台短信验证」设置页配置：
  log     开发模式：验证码写入应用日志（默认，免配置即可联调）
  aliyun  阿里云短信 dysmsapi（RPC v1.0 HMAC-SHA1 签名，无需 SDK 依赖）
  webhook 通用 HTTP 接口：URL 支持 {phone}/{code} 占位符，GET/POST JSON

实现参照前台会员插件（plugins/member/sms.py），按后台账号维度（user_id）
存储与频控，与前台会员体系互不影响。
"""
from __future__ import annotations

import re
import base64
import hashlib
import hmac
import secrets
import urllib.parse
from datetime import datetime, timedelta
from typing import Any

from flask import current_app

from app.extensions import db
from . import settings as cfg
from .models import AdminSms2FACode

PHONE_RE = re.compile(r'^1[3-9]\d{9}$')


def valid_phone(phone: str | None) -> bool:
    return bool(PHONE_RE.match(phone or ''))


def issue_code(user_id: int, phone: str, ip: str = '') -> tuple[bool, str]:
    """生成并发送验证码。返回 (ok: bool, error: str)。"""
    if not valid_phone(phone):
        return False, '手机号格式不正确'

    interval = cfg.int_cfg('admin_sms_2fa_send_interval', 60)
    daily_limit = cfg.int_cfg('admin_sms_2fa_daily_limit', 10)
    now = datetime.now()

    latest: AdminSms2FACode | None = AdminSms2FACode.query.filter_by(
        user_id=user_id).order_by(AdminSms2FACode.id.desc()).first()
    if latest and (now - latest.created_at).total_seconds() < interval:
        wait = interval - int((now - latest.created_at).total_seconds())
        return False, f'发送过于频繁，请 {wait} 秒后重试'

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = AdminSms2FACode.query.filter(
        AdminSms2FACode.user_id == user_id,
        AdminSms2FACode.created_at >= today_start,
    ).count()
    if sent_today >= daily_limit:
        return False, '今日发送次数已达上限，请明天再试'

    code = f'{secrets.randbelow(1000000):06d}'
    ttl = cfg.int_cfg('admin_sms_2fa_code_ttl', 300)
    row = AdminSms2FACode(
        user_id=user_id,
        phone=phone,
        code_hash=AdminSms2FACode.hash_code(phone, code),
        expires_at=now + timedelta(seconds=ttl),
        ip=ip or '',
    )
    db.session.add(row)
    db.session.flush()

    try:
        _send(phone, code)
    except Exception as e:
        # 发送失败：回滚记录，避免留下用户永远收不到的验证码
        db.session.rollback()
        current_app.logger.exception('admin sms 2fa send failed')
        return False, f'短信发送失败：{e}'
    db.session.commit()
    return True, ''


def verify_code(user_id: int, phone: str, code: str) -> bool:
    """校验验证码，并限制同一条验证码的连续失败次数。"""
    code = (code or '').strip()
    if not user_id or not phone or not code:
        return False
    row: AdminSms2FACode | None = AdminSms2FACode.query.filter_by(
        user_id=user_id, used=False,
    ).order_by(AdminSms2FACode.id.desc()).first()
    if row is None or row.is_expired or row.phone != phone:
        return False
    if not AdminSms2FACode.compare(row.code_hash, phone, code):
        row.fail_count = (row.fail_count or 0) + 1
        if row.fail_count >= cfg.int_cfg('admin_sms_2fa_max_attempts', 5):
            row.used = True
        db.session.commit()
        return False
    # 验证成功后，同账号的历史验证码一并失效
    AdminSms2FACode.query.filter_by(user_id=user_id, used=False).update(
        {'used': True}, synchronize_session=False)
    db.session.commit()
    return True


def has_active_code(user_id: int) -> bool:
    """是否仍有未使用且未过期的验证码（用于「已发送」提示与封禁判断）。"""
    return AdminSms2FACode.query.filter(
        AdminSms2FACode.user_id == user_id,
        AdminSms2FACode.used.is_(False),
        AdminSms2FACode.expires_at > datetime.now(),
    ).first() is not None


def resend_wait(user_id: int) -> int:
    """距离允许重新发送还需等待的秒数（0 = 可立即发送）。"""
    interval = cfg.int_cfg('admin_sms_2fa_send_interval', 60)
    latest = AdminSms2FACode.query.filter_by(user_id=user_id).order_by(
        AdminSms2FACode.id.desc()).first()
    if latest is None:
        return 0
    elapsed = (datetime.now() - latest.created_at).total_seconds()
    return max(0, int(interval - elapsed + 0.999))


# ============================================================
# 发送通道
# ============================================================

def _send(phone: str, code: str) -> None:
    provider = cfg.cfg('admin_sms_2fa_provider') or 'log'
    if provider == 'aliyun':
        _send_aliyun(phone, code)
    elif provider == 'webhook':
        _send_webhook(phone, code)
    else:
        _send_log(phone, code)


def _send_log(phone: str, code: str) -> None:
    # 开发/测试环境：验证码直接进日志，不产生真实短信费用
    current_app.logger.info('[后台短信验证] phone=%s code=%s（日志通道，未真实发送）', phone, code)


def _percent_encode(s: Any) -> str:
    # 阿里云 POP 签名要求 RFC3986：safe='~'
    return urllib.parse.quote(str(s), safe='~')


def _send_aliyun(phone: str, code: str) -> None:
    """阿里云短信 SendSms（RPC 风格，HMAC-SHA1 签名）。"""
    import requests

    key_id = cfg.cfg('admin_sms_2fa_aliyun_key_id')
    key_secret = cfg.cfg('admin_sms_2fa_aliyun_key_secret')
    sign_name = cfg.cfg('admin_sms_2fa_aliyun_sign')
    template_code = cfg.cfg('admin_sms_2fa_aliyun_template')
    if not all([key_id, key_secret, sign_name, template_code]):
        raise RuntimeError('阿里云短信参数未配置完整')

    params = {
        'AccessKeyId': key_id,
        'Action': 'SendSms',
        'Format': 'JSON',
        'RegionId': 'cn-hangzhou',
        'SignatureMethod': 'HMAC-SHA1',
        'SignatureNonce': secrets.token_hex(16),
        'SignatureVersion': '1.0',
        'Timestamp': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
        'Version': '2017-05-25',
        'PhoneNumbers': phone,
        'SignName': sign_name,
        'TemplateCode': template_code,
        'TemplateParam': '{"code":"%s"}' % code,
    }
    canonical = '&'.join(
        f'{_percent_encode(k)}={_percent_encode(v)}'
        for k, v in sorted(params.items())
    )
    string_to_sign = 'GET&%2F&' + _percent_encode(canonical)
    digest = hmac.new(
        (key_secret + '&').encode('utf-8'),
        string_to_sign.encode('utf-8'), hashlib.sha1
    ).digest()
    params['Signature'] = base64.b64encode(digest).decode('utf-8')

    resp = requests.get('https://dysmsapi.aliyuncs.com/', params=params, timeout=10)
    data: Any = resp.json()
    if data.get('Code') != 'OK':
        raise RuntimeError(data.get('Message') or data.get('Code') or '阿里云返回异常')


def _send_webhook(phone: str, code: str) -> None:
    """通用 HTTP 短信接口：URL 中 {phone}/{code} 占位符替换。"""
    import requests

    url_tpl = cfg.cfg('admin_sms_2fa_webhook_url')
    if not url_tpl:
        raise RuntimeError('通用短信接口地址未配置')
    url = url_tpl.replace('{phone}', phone).replace('{code}', code)
    # 发送前对最终 URL 做 SSRF 校验（协议白名单 + 内网 IP 拒绝）
    from app.utils.url_safety import assert_safe_external_url
    try:
        assert_safe_external_url(url)
    except ValueError as e:
        raise RuntimeError('短信接口地址不安全: {0}'.format(e))
    method = (cfg.cfg('admin_sms_2fa_webhook_method') or 'GET').upper()
    if method == 'POST':
        resp = requests.post(url, json={'phone': phone, 'code': code}, timeout=10)
    else:
        resp = requests.get(url, timeout=10)
    if resp.status_code >= 400:
        raise RuntimeError(f'接口返回 HTTP {resp.status_code}')
