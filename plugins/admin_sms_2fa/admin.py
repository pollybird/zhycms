"""后台短信验证插件：通道/策略配置与管理员手机号绑定管理。

路由挂在核心 admin_bp 上（endpoint 归入 admin.*），未启用插件时 404。
配置项写入全局 Setting（admin_sms_2fa_ 前缀，所有站点共用一套），保存即生效。
"""
from __future__ import annotations

from functools import wraps
from typing import Any, Callable

from flask import abort, flash, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from flask_babel import gettext as _gettext

from app.admin import admin_bp
from app.extensions import db
from app.models.audit import OP_CONFIG_CHANGE, OP_UPDATE
from app.models.user import User
from app.plugin_system import plugin_enabled
from app.utils.helpers import audit_log, permission_required

from . import settings as cfg
from . import sms
from .models import AdminSms2FABinding

AUDIT_MODULE = 'admin_sms_2fa'


def _gate(view: Callable[..., Any]) -> Callable[..., Any]:
    """插件启用守卫：未启用 → 404（不暴露插件路由存在性）。"""
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not plugin_enabled('admin_sms_2fa'):
            abort(404)
        return view(*args, **kwargs)
    return wrapper


def _save_bindings(users: list[User]) -> tuple[list[str], int]:
    """保存管理员手机号绑定，返回 (错误列表, 变更条数)。

    任一手机号格式非法或重复时整体不落库，避免部分保存造成困惑。
    """
    rows: list[tuple[User, str]] = []
    seen: dict[str, str] = {}
    for user in users:
        phone = (request.form.get(f'phone_{user.id}') or '').strip()
        if phone and not sms.valid_phone(phone):
            return [f'{user.username} 的手机号格式不正确（需为中国大陆 11 位手机号）'], 0
        if phone:
            if phone in seen:
                return [f'手机号 {phone} 同时绑定到 {seen[phone]} 与 {user.username}'], 0
            seen[phone] = user.username
        rows.append((user, phone))

    changed = 0
    for user, phone in rows:
        binding = AdminSms2FABinding.query.filter_by(user_id=user.id).first()
        if not phone:
            if binding is not None:
                db.session.delete(binding)
                changed += 1
            continue
        if binding is None:
            db.session.add(AdminSms2FABinding(user_id=user.id, phone=phone))
            changed += 1
        elif binding.phone != phone:
            binding.phone = phone
            changed += 1
    db.session.commit()
    return [], changed


@admin_bp.route('/sms-2fa', methods=['GET', 'POST'])
@_gate
@permission_required('admin_sms_2fa:manage')
def admin_sms_2fa_index() -> Response | str:
    users: list[User] = User.query.filter_by(is_deleted=False).order_by(User.id).all()

    if request.method == 'POST':
        action = request.form.get('action') or 'settings'
        if action == 'bindings':
            errors, changed = _save_bindings(users)
            if errors:
                flash(errors[0], 'danger')
            else:
                if changed:
                    audit_log(OP_UPDATE, AUDIT_MODULE, None, '手机号绑定',
                              {'changed': changed})
                flash(_gettext('手机号绑定已保存，下次登录即时生效'), 'success')
        else:
            try:
                changed_keys = cfg.save(request.form)
            except ValueError as e:
                flash(_gettext('保存失败：%(reason)s', reason=str(e)), 'danger')
                return redirect(url_for('admin.admin_sms_2fa_index'))
            if changed_keys:
                audit_log(OP_CONFIG_CHANGE, AUDIT_MODULE, None, '短信验证配置',
                          {'action': '更新', 'changed_keys': changed_keys})
                flash(_gettext('设置已保存，即时生效'), 'success')
            else:
                flash(_gettext('未检测到改动'), 'info')
        return redirect(url_for('admin.admin_sms_2fa_index'))

    bindings = {b.user_id: b for b in AdminSms2FABinding.query.all()}
    values = {key: cfg.cfg(key) for key in cfg.ALL_KEYS}
    unbound = sum(
        1 for user in users
        if not (bindings.get(user.id) and sms.valid_phone(bindings[user.id].phone))
    )
    return render_template(
        'admin/sms_2fa/settings.html',
        values=values,
        users=users,
        bindings=bindings,
        unbound_count=unbound,
    )
