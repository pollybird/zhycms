"""后台登录短信二次验证：登录挑战、验证码页、重发与取消。

登录流程：
  1. 核心校验账号密码通过后调用 ``challenge_login()``；
  2. 命中二次验证时清空会话、写入挑战（short-lived pending）并下发短信，
     跳转到独立验证码页；此时尚未 login_user，后台其他页面仍按未登录处理；
  3. 验证码校验通过后调用 ``finish_admin_login()`` 完成登录态、登录日志
     与审计写入；失败次数超限则要求重新登录。
"""
from __future__ import annotations

import time
from functools import wraps
from typing import Any, Callable

from flask import (
    abort, flash, redirect, render_template, request, session, url_for,
)
from flask_babel import gettext as _gettext

from app.admin import admin_bp
from app.extensions import db
from app.models.audit import OP_LOGIN
from app.models.user import User
from app.plugin_system import plugin_enabled
from app.utils.helpers import audit_log

from . import settings as cfg
from . import sms
from .models import AdminSms2FABinding

PENDING_KEY = 'admin_sms_2fa_pending'
PENDING_TTL = 600  # 密码校验通过后，验证码页最长保留 10 分钟
AUDIT_MODULE = 'admin_sms_2fa'


def mask_phone(phone: str) -> str:
    """手机号脱敏展示（保留前 3 位与后 4 位）。"""
    if len(phone) >= 7:
        return f'{phone[:3]}****{phone[-4:]}'
    return phone


def _gate(view: Callable[..., Any]) -> Callable[..., Any]:
    """插件启用守卫：未启用 → 404（不暴露插件路由存在性）。"""
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not plugin_enabled('admin_sms_2fa'):
            abort(404)
        return view(*args, **kwargs)
    return wrapper


def _binding(user_id: int) -> AdminSms2FABinding | None:
    """返回有效的手机号绑定（手机号为空或格式非法视为未绑定）。"""
    binding: AdminSms2FABinding | None = AdminSms2FABinding.query.filter_by(
        user_id=user_id).first()
    if binding is None or not sms.valid_phone(binding.phone):
        return None
    return binding


def challenge_login(user: User) -> Any:
    """插件钩子：密码校验通过后调用，返回验证码页跳转或 None（不拦截）。"""
    if not plugin_enabled('admin_sms_2fa'):
        return None

    binding = _binding(user.id)
    if binding is None:
        if cfg.cfg('admin_sms_2fa_unbound_policy') == 'deny':
            session.pop(PENDING_KEY, None)
            flash(_gettext('该账号未绑定用于二次验证的手机号，请联系超级管理员'), 'danger')
            return redirect(url_for('admin_auth.login'))
        # 默认策略：未绑定手机号的账号跳过二次验证，避免启用插件后全体锁死
        return None

    # 清空会话，丢弃登录前的预置数据（会话固定防护）；pending 为短时挑战
    session.clear()
    session[PENDING_KEY] = {
        'uid': user.id,
        'ts': time.time(),
        'next': request.args.get('next') or '',
    }

    ok, err = sms.issue_code(user.id, binding.phone, request.remote_addr or '')
    if ok:
        flash(_gettext('验证码已发送至 %(phone)s，请输入后完成登录',
                       phone=mask_phone(binding.phone)), 'info')
    elif sms.has_active_code(user.id):
        flash(_gettext('验证码已发送，请查收；未收到可稍后重新发送'), 'info')
    else:
        flash(_gettext('短信发送失败：%(err)s', err=err), 'danger')
    return redirect(url_for('admin.admin_sms_2fa_verify'))


def _load_pending() -> tuple[dict[str, Any], User] | None:
    """读取并校验待验证状态；失效时清理并返回 None。"""
    pending = session.get(PENDING_KEY)
    if not isinstance(pending, dict):
        return None
    try:
        uid = int(pending.get('uid') or 0)
        ts = float(pending.get('ts') or 0)
    except (TypeError, ValueError):
        uid, ts = 0, 0.0
    if not uid or time.time() - ts > PENDING_TTL:
        session.pop(PENDING_KEY, None)
        return None
    user = db.session.get(User, uid)
    if (user is None or user.is_deleted
            or not getattr(user, 'is_active_flag', True)):
        session.pop(PENDING_KEY, None)
        return None
    if _binding(user.id) is None:
        session.pop(PENDING_KEY, None)
        return None
    return pending, user


@admin_bp.route('/sms-2fa/verify', methods=['GET', 'POST'])
@_gate
def admin_sms_2fa_verify() -> Any:
    """短信验证码页：GET 展示表单，POST 校验并完成登录。"""
    loaded = _load_pending()
    if loaded is None:
        flash(_gettext('登录状态已失效，请重新登录'), 'warning')
        return redirect(url_for('admin_auth.login'))
    pending, user = loaded
    binding = _binding(user.id)
    if binding is None:
        session.pop(PENDING_KEY, None)
        flash(_gettext('手机号绑定已失效，请重新登录'), 'warning')
        return redirect(url_for('admin_auth.login'))

    if request.method == 'POST':
        code = (request.form.get('code') or '').strip()
        if not code:
            flash(_gettext('请输入短信验证码'), 'danger')
            return redirect(url_for('admin.admin_sms_2fa_verify'))
        if sms.verify_code(user.id, binding.phone, code):
            # 注意：finish_admin_login 内部会 session.clear()，须先取出 next
            next_url = pending.get('next') or ''
            from app.admin.auth import finish_admin_login
            target = finish_admin_login(user, next_url)
            audit_log(OP_LOGIN, AUDIT_MODULE, target_id=user.id,
                      target_name=user.username,
                      detail={'stage': 'sms_2fa_passed',
                              'ip': request.remote_addr or ''})
            return redirect(target)
        if not sms.has_active_code(user.id):
            session.pop(PENDING_KEY, None)
            flash(_gettext('验证码错误次数过多，请重新登录获取新验证码'), 'danger')
            return redirect(url_for('admin_auth.login'))
        flash(_gettext('验证码错误或已过期'), 'danger')
        return redirect(url_for('admin.admin_sms_2fa_verify'))

    return render_template(
        'admin/sms_2fa/verify.html',
        phone=mask_phone(binding.phone),
        retry_after=sms.resend_wait(user.id),
        pending_minutes=PENDING_TTL // 60,
    )


@admin_bp.route('/sms-2fa/resend', methods=['POST'])
@_gate
def admin_sms_2fa_resend() -> Any:
    """重新发送验证码（服务端按发送间隔/每日上限频控）。"""
    loaded = _load_pending()
    if loaded is None:
        flash(_gettext('登录状态已失效，请重新登录'), 'warning')
        return redirect(url_for('admin_auth.login'))
    _, user = loaded
    binding = _binding(user.id)
    if binding is None:
        session.pop(PENDING_KEY, None)
        flash(_gettext('手机号绑定已失效，请重新登录'), 'warning')
        return redirect(url_for('admin_auth.login'))
    ok, err = sms.issue_code(user.id, binding.phone, request.remote_addr or '')
    if ok:
        flash(_gettext('验证码已重新发送'), 'success')
    else:
        flash(_gettext('发送失败：%(err)s', err=err), 'warning')
    return redirect(url_for('admin.admin_sms_2fa_verify'))


@admin_bp.route('/sms-2fa/cancel', methods=['POST'])
@_gate
def admin_sms_2fa_cancel() -> Any:
    """取消本次登录，返回登录页。"""
    session.pop(PENDING_KEY, None)
    flash(_gettext('已取消登录'), 'info')
    return redirect(url_for('admin_auth.login'))
