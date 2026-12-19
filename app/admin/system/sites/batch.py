"""站点管理 · batch（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any

from flask import (render_template, redirect, url_for, request, flash, session,
                   current_app, abort, jsonify, send_file)
from flask_babel import gettext as _gettext
from werkzeug.wrappers import Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from ....extensions import db, cache
from ....models.site import Site, DEFAULT_SITE_ID
from ....models.column import Column
from ....models.article import Article
from ....models.fragment import Fragment
from ....models.audit import (
    OP_CREATE, OP_UPDATE, OP_DELETE, OP_BATCH, OP_OTHER, MODULE_SITE, MODULE_ROLE,
)
from ....utils.helpers import permission_required, audit_log
from ....utils.themes import list_theme_records
from ....services.site_domains import (
    invalidate_site_domain_cache, parse_domain_lines, sync_site_domains,
    validate_domain_ownership, validate_subdomain_scope,
)
from ....sites import SESSION_KEY, invalidate_site_cache, can_access_site, current_site_id
from ... import admin_bp

from .helpers import *

def _parse_site_ids() -> list[int]:
    ids: list[int] = []
    for raw in request.form.getlist('site_ids'):
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    return ids


@admin_bp.route('/sites/batch', methods=['POST'])
@permission_required('site:manage')
def site_batch() -> Response:
    from ....services.site_clone import move_site_to_recycle

    action = request.form.get('action') or ''
    if action not in ('enable', 'disable', 'delete'):
        flash(_gettext('批量操作不合法'), 'danger')
        return redirect(url_for('admin.site_index'))

    site_ids = _parse_site_ids()
    if not site_ids:
        flash(_gettext('请先选择站点'), 'warning')
        return redirect(url_for('admin.site_index'))

    done: list[int] = []
    skipped: list[str] = []
    for site in Site.query.filter(Site.id.in_(site_ids)).all():
        if site.id == DEFAULT_SITE_ID or site.is_default:
            skipped.append(site.name)
            continue
        try:
            if action == 'delete':
                if site.is_deleted:
                    skipped.append(site.name)
                    continue
                move_site_to_recycle(site, deleted_by=_current_user_id())
            else:
                new_status = 'open' if action == 'enable' else 'closed'
                old_status = site.status
                site.status = new_status
                db.session.commit()
                if old_status != new_status:
                    _emit_site_status(site, old_status)
            done.append(site.id)
        except (SQLAlchemyError, ValueError) as e:
            db.session.rollback()
            current_app.logger.warning('批量操作站点 %s 失败：%s', site.id, e)
            skipped.append(site.name)

    _invalidate_all()
    if session.get(SESSION_KEY) in done and action == 'delete':
        session.pop(SESSION_KEY, None)
    audit_log(OP_BATCH, MODULE_SITE, detail={
        'action': action, 'site_ids': done, 'skipped': skipped})
    flash(_gettext('批量{}完成：成功 {} 个，跳过 {} 个').format(
        {'enable': '启用', 'disable': '停用', 'delete': '删除'}[action],
        len(done), len(skipped)), 'success')
    return redirect(url_for('admin.site_index'))


@admin_bp.route('/sites/batch/assign-role', methods=['POST'])
@permission_required('site:manage')
def site_batch_assign_role() -> Response:
    from ....models.rbac import Role, UserRole
    from ....models.user import User
    from ....services.user_service import assignable_site_roles

    user_id: Any = request.form.get('user_id')
    role_code = (request.form.get('role_code') or '').strip()
    site_ids = _parse_site_ids()

    user = db.session.get(User, int(user_id)) if (user_id or '').isdigit() else None
    role = Role.query.filter_by(code=role_code, is_deleted=False).first()
    allowed = {r.code for r in assignable_site_roles()}
    if user is None or role is None or role.code not in allowed:
        flash(_gettext('用户或站点角色不合法'), 'danger')
        return redirect(url_for('admin.site_index'))
    if not site_ids:
        flash(_gettext('请先选择站点'), 'warning')
        return redirect(url_for('admin.site_index'))

    assigned = 0
    for site in Site.query.filter(
            Site.id.in_(site_ids), Site.is_deleted.is_(False)).all():
        exists = UserRole.query.filter_by(
            user_id=user.id, role_id=role.id, site_id=site.id).first()
        if exists is not None:
            continue
        db.session.add(UserRole(user_id=user.id, role_id=role.id,
                                site_id=site.id))
        assigned += 1
    db.session.commit()
    audit_log(OP_BATCH, MODULE_ROLE, target_id=user.id,
              target_name=user.username,
              detail={'action': 'assign_site_role', 'role': role.code,
                      'site_ids': site_ids, 'assigned': assigned})
    flash(_gettext('已为 {} 在 {} 个站点分配角色「{}」').format(
        user.username, assigned, role.name), 'success')
    return redirect(url_for('admin.site_index'))


@admin_bp.route('/sites/recycle')
@permission_required('site:manage')
def site_recycle() -> str:
    from ....models.site_recycle import SiteRecycleBin

    records = SiteRecycleBin.query.filter(
        SiteRecycleBin.restored_at.is_(None)).order_by(
        SiteRecycleBin.deleted_at.desc()).all()
    return render_template('admin/system/site_recycle.html', records=records,
                           now=datetime.now(),
                           current_site_id=current_site_id())


@admin_bp.route('/sites/recycle/<int:rid>/restore', methods=['POST'])
@permission_required('site:manage')
def site_recycle_restore(rid: int) -> Response:
    from ....models.site_recycle import SiteRecycleBin
    from ....services.site_clone import restore_site

    record = db.session.get(SiteRecycleBin, rid)
    if record is None or record.restored_at is not None:
        flash(_gettext('回收站记录不存在'), 'danger')
        return redirect(url_for('admin.site_recycle'))
    try:
        site = restore_site(record)
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('admin.site_recycle'))
    _invalidate_all()
    flash(_gettext('站点「{}」已恢复，当前为关闭状态').format(site.name), 'success')
    return redirect(url_for('admin.site_recycle'))


@admin_bp.route('/sites/recycle/<int:rid>/purge', methods=['POST'])
@permission_required('site:manage')
def site_recycle_purge(rid: int) -> Response:
    from ....models.site_recycle import SiteRecycleBin
    from ....services.site_backup import BackupError
    from ....services.site_clone import purge_site

    if not _is_super_user():
        abort(403)
    record = db.session.get(SiteRecycleBin, rid)
    if record is None or record.restored_at is not None:
        flash(_gettext('回收站记录不存在'), 'danger')
        return redirect(url_for('admin.site_recycle'))
    try:
        purge_site(record.site_id, created_by=_current_user_id())
    except (BackupError, ValueError) as e:
        flash(_gettext('彻底删除失败（已保留站点）：{}').format(e), 'danger')
        return redirect(url_for('admin.site_recycle'))
    db.session.delete(record)
    db.session.commit()
    _invalidate_all()
    flash(_gettext('站点已彻底删除，删除前备份已保留'), 'success')
    return redirect(url_for('admin.site_recycle'))



__all__ = ['_parse_site_ids', 'site_batch', 'site_batch_assign_role', 'site_recycle', 'site_recycle_restore', 'site_recycle_purge']
