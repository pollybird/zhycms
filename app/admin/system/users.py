"""模块1：多用户RBAC权限管理 —— 后台账号、角色、栏目专属权限管理。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from flask import (
    render_template, redirect, url_for, request, flash, abort, jsonify,
)
from flask_babel import gettext as _gettext
from werkzeug.wrappers import Response
from flask_login import current_user

from ...extensions import db
from ...models.user import User
from ...models.column import Column
from ...sites import current_site_id
from ...models.site import Site
from ...models.rbac import (
    Role, Permission, UserRole, UserColumnPermission, UserSitePermission,
    ROLE_SUPER_ADMIN, ROLE_CONTENT_EDITOR,
)
from ...utils.helpers import permission_required, audit_log
from ...utils.db_utils import escape_like, LIKE_ESCAPE
from ...models.audit import (
    OP_CREATE, OP_UPDATE, OP_DELETE, OP_USER_MANAGE,
    MODULE_USER, MODULE_ROLE,
)
from ...services.user_service import (
    assignable_site_roles, create_user, is_platform_admin,
    managed_site_ids, update_user, user_in_scope,
)
from .. import admin_bp


# ============================================================
# 工具函数
# ============================================================

def _build_tree_with_depth(
    columns: list[Column], parent_id: int | None = None, depth: int = 0
) -> list[Column]:
    """构建带层级的栏目列表。"""
    result: list[Column] = []
    for col in columns:
        if col.parent_id == parent_id:
            col._depth = depth
            result.append(col)
            result.extend(_build_tree_with_depth(columns, col.id, depth + 1))
    return result


def _get_roles_for_form() -> list[Role]:
    return Role.query.filter_by(is_deleted=False).order_by(Role.id.asc()).all()


def _get_all_columns_tree() -> list[Column]:
    cols = Column.query.filter_by(
        is_deleted=False, site_id=current_site_id()).all()
    return _build_tree_with_depth(cols)


def _get_sites_for_form() -> list[Site]:
    """站点专属权限可选站点（v3.2.3：平台管理员全部，站点管理员仅授权站点）。"""
    if is_platform_admin():
        return Site.active_sites()
    from ...sites import accessible_sites
    return accessible_sites(current_user)


def _require_platform_admin() -> None:
    """角色/权限配置属于平台级功能，站点管理员不可访问。"""
    if not is_platform_admin():
        abort(403)


# ============================================================
# 后台账号管理
# ============================================================

@admin_bp.route('/users')
@permission_required('system:user_manage')
def user_index() -> str:
    page = max(int(request.args.get('page', 1)), 1)
    keyword = (request.args.get('keyword') or '').strip()
    role_filter = request.args.get('role', '')
    status_filter = request.args.get('status', '')

    query = User.query.filter_by(is_deleted=False)
    platform_admin = is_platform_admin()
    # v3.2.3：站点管理员只能看到完全处于自己站点范围内的账号
    if not platform_admin:
        managed = managed_site_ids()
        if managed:
            in_scope = db.session.query(UserRole.user_id).filter(
                UserRole.site_id.in_(list(managed)))
            out_scope = db.session.query(UserRole.user_id).filter(db.or_(
                UserRole.site_id.is_(None),
                UserRole.site_id.notin_(list(managed))))
            query = query.filter(
                User.is_super.is_(False),
                User.id.in_(in_scope),
                ~User.id.in_(out_scope),
            )
        else:
            query = query.filter(User.id < 0)
    if keyword:
        # v3.1.9 VULN-010：转义 LIKE 通配符
        like = f'%{escape_like(keyword)}%'
        query = query.filter(
            db.or_(User.username.like(like, escape=LIKE_ESCAPE),
                   User.nickname.like(like, escape=LIKE_ESCAPE),
                   User.email.like(like, escape=LIKE_ESCAPE))
        )
    if status_filter == 'active':
        query = query.filter_by(is_active_flag=True)
    elif status_filter == 'disabled':
        query = query.filter_by(is_active_flag=False)

    pagination = query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    users = pagination.items

    # 预加载角色信息（含站点级角色所属站点）
    user_ids = [u.id for u in users]
    if user_ids:
        links = UserRole.query.filter(UserRole.user_id.in_(user_ids)).all()
        site_ids = {l.site_id for l in links if l.site_id is not None}
        site_names: dict[int, str] = {}
        if site_ids:
            site_names = {s.id: s.name for s in Site.query.filter(
                Site.id.in_(site_ids)).all()}
        user_roles: dict[int, list[tuple[Any, str | None]]] = {}
        for l in links:
            user_roles.setdefault(l.user_id, []).append(
                (l.role, site_names.get(l.site_id)))
        for u in users:
            u._roles = user_roles.get(u.id, [])
    else:
        for u in users:
            u._roles = []

    roles = _get_roles_for_form()
    return render_template(
        'admin/users/index.html',
        users=users, pagination=pagination,
        keyword=keyword, role_filter=role_filter, status_filter=status_filter,
        roles=roles, platform_admin=platform_admin,
    )


@admin_bp.route('/users/create', methods=['GET', 'POST'])
@permission_required('system:user_manage')
def user_create() -> Response | str:
    if request.method == 'POST':
        user, messages = create_user(form_data=request.form)
        for category, msg in messages:
            flash(msg, category)
        if user is not None:
            return redirect(url_for('admin.user_index'))

    return render_template(
        'admin/users/form.html',
        user=None, roles=_get_roles_for_form(),
        columns=_get_all_columns_tree(),
        sites=_get_sites_for_form(),
        site_roles=assignable_site_roles(),
        platform_admin=is_platform_admin(),
    )


@admin_bp.route('/users/<int:uid>/edit', methods=['GET', 'POST'])
@permission_required('system:user_manage')
def user_edit(uid: int) -> Response | str:
    user = User.query.filter_by(id=uid, is_deleted=False).first()
    if user is None:
        abort(404)
    # v3.2.3：站点管理员只能管理自己站点范围内的账号
    if not user_in_scope(user):
        abort(403)
    # 禁止修改自己的权限（防止越权操作，让超级管理员之间互改）
    if user.id == current_user.id and not current_user.is_super:
        flash(_gettext('不能修改自己的账号权限，请联系其他超级管理员'), 'warning')
        return redirect(url_for('admin.user_index'))

    if request.method == 'POST':
        updated, messages = update_user(user, form_data=request.form)
        for category, msg in messages:
            flash(msg, category)
        if updated is not None:
            return redirect(url_for('admin.user_index'))

    # 当前分配的全局角色ID集合（站点级角色在站点表中单独展示）
    user_role_ids = {r.role_id for r in UserRole.query.filter_by(
        user_id=user.id, site_id=None).all()}
    site_role_map = {r.site_id: r.role_id for r in UserRole.query.filter(
        UserRole.user_id == user.id, UserRole.site_id.isnot(None)).all()}
    # 当前分配的栏目权限
    col_perms = UserColumnPermission.query.filter_by(user_id=user.id).all()
    user_column_ids = {p.column_id for p in col_perms}
    can_review_map = {p.column_id: p.can_review for p in col_perms}
    can_publish_map = {p.column_id: p.can_publish for p in col_perms}
    # 当前分配的站点权限（v3.2.0 站群）
    site_perms = UserSitePermission.query.filter_by(user_id=user.id).all()
    user_site_ids = {p.site_id for p in site_perms}
    site_review_map = {p.site_id: p.can_review for p in site_perms}
    site_publish_map = {p.site_id: p.can_publish for p in site_perms}

    return render_template(
        'admin/users/form.html',
        user=user, roles=_get_roles_for_form(),
        columns=_get_all_columns_tree(),
        sites=_get_sites_for_form(),
        site_roles=assignable_site_roles(),
        platform_admin=is_platform_admin(),
        user_role_ids=user_role_ids,
        site_role_map=site_role_map,
        user_column_ids=user_column_ids,
        can_review_map=can_review_map,
        can_publish_map=can_publish_map,
        user_site_ids=user_site_ids,
        site_review_map=site_review_map,
        site_publish_map=site_publish_map,
    )


@admin_bp.route('/users/<int:uid>/toggle', methods=['POST'])
@permission_required('system:user_manage')
def user_toggle(uid: int) -> Response:
    user = User.query.filter_by(id=uid, is_deleted=False).first() or abort(404)
    if not user_in_scope(user):
        abort(403)
    if user.id == current_user.id:
        flash(_gettext('不能禁用自己的账号'), 'warning')
        return redirect(url_for('admin.user_index'))
    user.is_active_flag = not user.is_active_flag
    db.session.commit()
    msg = '已启用' if user.is_active_flag else '已禁用'
    flash(_gettext('{0}账号：{1}').format(msg, user.username), 'success')
    audit_log(OP_USER_MANAGE, MODULE_USER, user.id, user.username,
              {'action': 'toggle', 'is_active_flag': user.is_active_flag})
    return redirect(url_for('admin.user_index'))


@admin_bp.route('/users/<int:uid>/delete', methods=['POST'])
@permission_required('system:user_manage')
def user_delete(uid: int) -> Response:
    user = User.query.filter_by(id=uid, is_deleted=False).first() or abort(404)
    if not user_in_scope(user):
        abort(403)
    if user.id == current_user.id:
        flash(_gettext('不能删除自己的账号'), 'warning')
        return redirect(url_for('admin.user_index'))
    if user.is_super and User.query.filter_by(is_super=True, is_deleted=False).count() <= 1:
        flash(_gettext('至少保留一个超级管理员账号'), 'danger')
        return redirect(url_for('admin.user_index'))
    user.is_deleted = True
    user.is_active_flag = False
    db.session.commit()
    flash(_gettext('已删除账号：{0}').format(user.username), 'success')
    audit_log(OP_DELETE, MODULE_USER, user.id, user.username, {})
    return redirect(url_for('admin.user_index'))


@admin_bp.route('/users/<int:uid>/reset-password', methods=['POST'])
@permission_required('system:user_manage')
def user_reset_password(uid: int) -> Response:
    """超级管理员/站点管理员重置指定账号密码。"""
    user = User.query.filter_by(id=uid, is_deleted=False).first() or abort(404)
    if not user_in_scope(user):
        abort(403)
    new_pwd = request.form.get('new_password') or ''
    # v3.1.10 VULN-015：后台新密码策略（12 位 + 四类字符）
    from ...utils.password_policy import validate_password
    ok, msg = validate_password(new_pwd)
    if not ok:
        flash(msg, 'danger')
        return redirect(url_for('admin.user_edit', uid=uid))
    user.set_password(new_pwd)
    # 重置锁定计数
    user.login_fail_count = 0
    user.locked_until = None
    db.session.commit()
    flash(_gettext('密码重置成功，用户锁定状态已解除'), 'success')
    audit_log(OP_USER_MANAGE, MODULE_USER, user.id, user.username, {'action': 'reset_password'})
    return redirect(url_for('admin.user_edit', uid=uid))


# ============================================================
# 角色管理（预设为主，支持自定义角色权限微调）
# ============================================================

@admin_bp.route('/roles')
@permission_required('system:user_manage')
def role_index() -> str:
    _require_platform_admin()
    roles = Role.query.filter_by(is_deleted=False).order_by(Role.id.asc()).all()
    perms = Permission.query.order_by(Permission.group.asc(), Permission.code.asc()).all()
    # 按 group 分组展示
    groups: dict[str, list[Permission]] = {}
    for p in perms:
        groups.setdefault(p.group, []).append(p)
    return render_template('admin/users/roles.html', roles=roles,
                           permission_groups=groups)


@admin_bp.route('/roles/<int:rid>/permissions', methods=['POST'])
@permission_required('system:user_manage')
def role_save_permissions(rid: int) -> Response:
    _require_platform_admin()
    role = Role.query.filter_by(id=rid, is_deleted=False).first() or abort(404)
    if role.code == ROLE_SUPER_ADMIN:
        flash(_gettext('超级管理员角色权限不可修改（由 is_super 字段兜底）'), 'warning')
        return redirect(url_for('admin.role_index'))
    codes = request.form.getlist('permission_codes[]')
    # 只接收存在于 permissions 表的 code
    valid = {p.code for p in Permission.query.all()}
    codes = [c for c in codes if c in valid]
    from ...models.rbac import RolePermission
    RolePermission.ensure_for_role(role.id, codes)
    db.session.commit()
    flash(_gettext('角色「{0}」的权限已保存').format(role.name), 'success')
    audit_log(OP_UPDATE, MODULE_ROLE, role.id, role.name,
              {'permission_codes_count': len(codes)})
    return redirect(url_for('admin.role_index'))


@admin_bp.route('/roles/create', methods=['GET', 'POST'])
@permission_required('system:user_manage')
def role_create() -> Response | str:
    _require_platform_admin()
    if request.method == 'POST':
        code = (request.form.get('code') or '').strip().lower()
        name = (request.form.get('name') or '').strip()
        description = (request.form.get('description') or request.form.get('remark') or '').strip()
        if not code or not code.replace('_', '').isalnum():
            flash(_gettext('角色代码必填，只能包含字母数字下划线'), 'danger')
        elif not name:
            flash(_gettext('角色名称必填'), 'danger')
        elif Role.query.filter_by(code=code, is_deleted=False).first():
            flash(_gettext('角色代码已存在'), 'danger')
        else:
            role = Role(code=code, name=name, description=description, is_system=False)
            db.session.add(role)
            db.session.commit()
            flash(_gettext('角色「{0}」创建成功').format(name), 'success')
            audit_log(OP_CREATE, MODULE_ROLE, role.id, role.name, {'code': code})
            return redirect(url_for('admin.role_index'))
    from ...models.rbac import Permission as _Perm
    perms = _Perm.query.order_by(_Perm.group.asc(), _Perm.code.asc()).all()
    return render_template('admin/users/role_form.html', role=None,
                           all_permissions=perms, role_permissions=[],
                           group_label_map={})


@admin_bp.route('/roles/<int:rid>/edit', methods=['GET', 'POST'])
@permission_required('system:user_manage')
def role_edit(rid: int) -> Response | str:
    _require_platform_admin()
    role = Role.query.filter_by(id=rid, is_deleted=False).first() or abort(404)
    if request.method == 'POST':
        if role.is_system:
            flash(_gettext('系统预设角色的代码/名称不可修改（仅可修改备注）'), 'warning')
            remark = (request.form.get('description') or request.form.get('remark') or '').strip()
            role.description = remark
        else:
            code = (request.form.get('code') or '').strip().lower()
            name = (request.form.get('name') or '').strip()
            description = (request.form.get('description') or request.form.get('remark') or '').strip()
            if not code or not code.replace('_', '').isalnum():
                flash(_gettext('角色代码必填，只能包含字母数字下划线'), 'danger')
                return redirect(url_for('admin.role_edit', rid=rid))
            if not name:
                flash(_gettext('角色名称必填'), 'danger')
                return redirect(url_for('admin.role_edit', rid=rid))
            dup = Role.query.filter(Role.code == code, Role.id != role.id,
                                    Role.is_deleted.is_(False)).first()
            if dup:
                flash(_gettext('角色代码已存在'), 'danger')
                return redirect(url_for('admin.role_edit', rid=rid))
            role.code = code
            role.name = name
            role.description = description
        db.session.commit()
        flash(_gettext('角色「{0}」修改成功').format(role.name), 'success')
        audit_log(OP_UPDATE, MODULE_ROLE, role.id, role.name, {})
        return redirect(url_for('admin.role_index'))
    from ...models.rbac import Permission as _Perm
    perms = _Perm.query.order_by(_Perm.group.asc(), _Perm.code.asc()).all()
    return render_template('admin/users/role_form.html', role=role,
                           all_permissions=perms, role_permissions=perms,
                           group_label_map={})


@admin_bp.route('/roles/<int:rid>/delete', methods=['POST'])
@permission_required('system:user_manage')
def role_delete(rid: int) -> Response:
    _require_platform_admin()
    role = Role.query.filter_by(id=rid, is_deleted=False).first() or abort(404)
    if role.is_system:
        flash(_gettext('系统预设角色不可删除'), 'danger')
        return redirect(url_for('admin.role_index'))
    # 检查是否有用户绑定该角色
    bound_count = UserRole.query.filter_by(role_id=role.id).count()
    if bound_count:
        flash(_gettext('该角色有 {0} 个用户绑定，请先移除后再删除').format(bound_count), 'warning')
        return redirect(url_for('admin.role_index'))
    role.is_deleted = True
    db.session.commit()
    flash(_gettext('角色已删除'), 'success')
    audit_log(OP_DELETE, MODULE_ROLE, role.id, role.name, {})
    return redirect(url_for('admin.role_index'))
