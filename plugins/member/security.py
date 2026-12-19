"""前台会员会话与访问控制。

独立于后台管理员的 Flask-Login 会话（session['_user_id']）：
会员登录态使用独立 session 键，两套登录互不影响。
"""
from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import session, g, request, redirect, url_for, flash
from flask_babel import gettext as _gettext

from app.extensions import db
from .models import Member

SESSION_KEY = 'member_id'


def login_member(member: Member, remember: bool = False) -> None:
    """建立前台会员登录态。

    v3.1.9 VULN-008：登录前清空会话，丢弃攻击者预置的 session（会话固定）。
    调用方若在登录后才读取登录前的 session 数据（如 OAuth 的 next），
    需先取出到局部变量。
    """
    session.clear()
    session[SESSION_KEY] = member.id
    session.permanent = bool(remember)


def logout_member() -> None:
    session.pop(SESSION_KEY, None)


def current_member() -> Member | None:
    """返回当前登录会员（请求级缓存）；未登录/已禁用/已删除返回 None。"""
    if not session.get(SESSION_KEY):
        return None
    if hasattr(g, '_member'):
        return g._member
    member: Member | None = db.session.get(Member, session[SESSION_KEY])
    if member is None or member.is_deleted or not member.is_enabled:
        session.pop(SESSION_KEY, None)
        g._member = None
        return None
    # v3.2.1：独立会员模式下，会员会话必须与当前站点一致，否则按未登录处理
    from .scope import check_session_member_scope
    if not check_session_member_scope(member):
        session.pop(SESSION_KEY, None)
        g._member = None
        return None
    g._member = member
    return member


def is_authenticated() -> bool:
    return current_member() is not None


def login_url() -> str:
    """登录页地址（供核心前台守卫跳转）。"""
    return url_for('member_frontend.login')


def member_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """前台会员登录守卫：未登录跳登录页并回跳。"""
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        member = current_member()
        if member is None:
            flash(_gettext('请先登录后再访问该页面'), 'warning')
            return redirect(url_for('member_frontend.login', next=request.path))
        return view(*args, **kwargs)
    return wrapper
