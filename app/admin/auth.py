"""后台认证：登录/注销/初始化。

模块5 安全加固：
- 连续失败 5 次（可配置）锁定 10 分钟（可配置）
- 锁定时拒绝登录，日志标记 result=locked
- 登录成功后，对比上次登录城市/IP，若异常则在 session 中放 flash 供下次 dashboard 提醒
"""
from __future__ import annotations

from datetime import datetime

from flask import (
    render_template, redirect, url_for, request,
    flash, session, Response, current_app
)
from werkzeug.wrappers import Response as BaseResponse
from flask_babel import gettext as _gettext
from flask_login import login_user, logout_user, current_user, login_required

from ..extensions import db
from ..models.user import User
from ..models.setting import Setting
from ..utils.helpers import log_login, audit_log
from ..utils.captcha import generate_captcha
from ..utils.ip_locator import locate_city, is_abnormal_login
from ..models.audit import OP_LOGIN, OP_LOGOUT, MODULE_USER
from . import admin_auth_bp


def _login_max_fail() -> int:
    try:
        return max(int(Setting.get('login_max_fail', '5')), 1)
    except ValueError:
        return 5


def _login_lock_minutes() -> int:
    try:
        return max(int(Setting.get('login_lock_minutes', '10')), 1)
    except ValueError:
        return 10


def _is_initialized() -> bool:
    return User.query.filter_by(is_deleted=False).first() is not None


# ============================================================
# 登录 / 注销
# ============================================================

@admin_auth_bp.route('/login', methods=['GET', 'POST'])
def login() -> BaseResponse | str:
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard'))

    if not _is_initialized():
        return redirect(url_for('setup.index'))

    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''
        captcha = (request.form.get('captcha') or '').strip().lower()
        # v3.1.2 M5（GitCode issue #2）：验证码一次性消费，无论比对结果先 pop，
        # 防止密码错误分支未失效验证码导致同码可复用暴力枚举密码。
        session_captcha = (session.pop('captcha', None) or '').lower()

        if not captcha or captcha != session_captcha:
            flash(_gettext('验证码错误'), 'danger')
            log_login(username, 'failed', '验证码错误')
            return render_template('admin/login.html', username=username)

        user = User.query.filter_by(username=username, is_deleted=False).first()

        # 模块5：账号锁定校验
        if user and user.is_locked:
            remaining = int((user.locked_until - datetime.now()).total_seconds())
            mm, ss = divmod(remaining, 60) if remaining > 0 else (0, 0)
            msg = _gettext('账号已被锁定，请 %(mm)d 分 %(ss)d 秒后再试') % {'mm': mm, 'ss': ss}
            flash(msg, 'danger')
            log_login(username, 'locked', msg, user_id=user.id)
            audit_log(OP_LOGIN, MODULE_USER, target_id=user.id, target_name=username,
                      detail=f'登录失败：账号锁定（连续密码错误超过{_login_max_fail()}次）')
            return render_template('admin/login.html', username=username)

        if user is None or not user.is_active_flag or not user.check_password(password):
            # 密码错误：记录失败计数；只有该账号存在才计数（避免用枚举用户名来消耗计数）
            if user and not user.is_deleted:
                user.record_login_fail(max_fail=_login_max_fail(),
                                       lock_minutes=_login_lock_minutes())
                try:
                    db.session.commit()
                except Exception as exc:
                    db.session.rollback()
                    current_app.logger.warning('登录失败计数写入失败，已回滚：%s', exc)
                if user.is_locked:
                    _lf = _login_max_fail()
                    _ll = _login_lock_minutes()
                    msg = _gettext('连续密码错误 %(n)d 次，账号锁定 %(m)d 分钟') % {'n': _lf, 'm': _ll}
                    log_login(username, 'locked', msg, user_id=user.id)
                    audit_log(OP_LOGIN, MODULE_USER, target_id=user.id, target_name=username, detail=msg)
                    flash(msg, 'danger')
                    return render_template('admin/login.html', username=username)
            flash(_gettext('账号或密码错误'), 'danger')
            log_login(username, 'failed', '账号或密码错误', user_id=user.id if user else None)
            return render_template('admin/login.html', username=username)

        # v3.4.0：插件后台登录二次验证（如短信验证码）。
        # 仅在密码校验通过后调用；返回响应则中断登录，由插件验证通过后
        # 调用 finish_admin_login() 完成会话、登录日志与审计写入。
        from .. import plugin_system
        challenge = plugin_system.admin_login_challenge(user)
        if challenge is not None:
            audit_log(OP_LOGIN, MODULE_USER, target_id=user.id, target_name=username,
                      detail={'ip': request.remote_addr or '',
                              'stage': 'password_ok_second_factor'})
            return challenge

        return redirect(finish_admin_login(user, request.args.get('next') or ''))

    return render_template('admin/login.html')


def _safe_next_url(raw: str) -> str:
    """安全跳转地址：仅允许站内相对路径（v2.4.1 防开放重定向）。"""
    if (not raw
            or not raw.startswith('/')
            or raw.startswith('//')
            or raw.startswith('/\\')):
        return url_for('admin.dashboard')
    return raw


def finish_admin_login(user: User, next_url: str = '') -> str:
    """完成登录：写会话、更新最近登录信息、记录登录日志与审计。

    二次验证插件在验证码校验通过后调用；无二次验证时由 login() 直接调用。
    返回安全跳转地址（默认后台首页）。
    """
    # v3.1.9 VULN-008：登录前清空会话，丢弃攻击者预置的 session（会话固定）
    session.clear()
    login_user(user, remember=False)
    user.reset_login_fail()

    # IP / 城市 + 异地提醒
    ip = request.remote_addr or ''
    last_ip = user.last_login_ip or ''
    try:
        city = locate_city(ip)
    except Exception as exc:
        # 归属地查询失败不阻断登录，城市留空
        current_app.logger.warning('登录 IP 归属地查询失败（%s）：%s', ip, exc)
        city = ''
    abnormal = (Setting.get('login_abnormal_city_alert') == 'on'
                and is_abnormal_login(ip, last_ip))
    if abnormal:
        session['login_abnormal_alert'] = {
            'city': city or '未知',
            'ip': ip,
            'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }

    user.last_login_at = datetime.now()
    user.last_login_ip = ip
    if city:
        user.last_login_city = city
    db.session.commit()

    log_login(user.username, 'success', user_id=user.id, city=city)
    audit_log(OP_LOGIN, MODULE_USER, target_id=user.id, target_name=user.username,
              detail={'ip': ip, 'city': city, 'abnormal': abnormal})
    return _safe_next_url(next_url)


def divmax(a: int, b: int) -> tuple[int, int]:
    """避免 lint 报错的临时 helper。"""
    return divmod(a, b) if b else (0, 0)


@admin_auth_bp.route('/logout', methods=['POST'])
@login_required
def logout() -> BaseResponse:
    uid = getattr(current_user, 'id', None)
    uname = getattr(current_user, 'username', '')
    audit_log(OP_LOGOUT, MODULE_USER, target_id=uid, target_name=uname,
              detail={'ip': request.remote_addr or ''})
    logout_user()
    return redirect(url_for('admin_auth.login'))


@admin_auth_bp.route('/captcha')
def captcha() -> BaseResponse:
    code, image_data = generate_captcha()
    session['captcha'] = code
    return Response(image_data, mimetype='image/png')
