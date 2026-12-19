"""站点管理 · backup（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, cast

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

def _backup_token(site_id: int, filename: str) -> str:
    serializer = URLSafeTimedSerializer(
        cast(str | bytes, current_app.secret_key), salt='site-backup')
    return serializer.dumps({'site_id': site_id, 'filename': filename})


def _render_backups(
    site: Site, pending: dict[str, Any] | None = None
) -> str:
    from ....services.site_backup import list_site_backups

    items = list_site_backups(site.id)
    for item in items:
        item['download_token'] = _backup_token(site.id, item['filename'])
    return render_template(
        'admin/system/site_backups.html', site=site, backups=items,
        pending=pending, current_site_id=current_site_id())


@admin_bp.route('/sites/<int:sid>/backups')
@permission_required('site:manage')
def site_backups(sid: int) -> str:
    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    return _render_backups(site)


@admin_bp.route('/sites/<int:sid>/backups/export', methods=['POST'])
@permission_required('site:manage')
def site_backup_export(sid: int) -> Response:
    from ....services.site_backup import BackupError, export_site

    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    try:
        result = export_site(site.id, created_by=_current_user_id())
    except BackupError as e:
        flash(str(e), 'danger')
        return redirect(url_for('admin.site_backups', sid=site.id))
    flash(_gettext('备份已生成：{}（{} 字节）').format(
        result['filename'], result['size']), 'success')
    return redirect(url_for('admin.site_backups', sid=site.id))


@admin_bp.route('/sites/<int:sid>/backups/import', methods=['POST'])
@permission_required('site:manage')
def site_backup_import(sid: int) -> Response | str:
    from ....services.site_backup import (
        BackupError, discard_incoming, import_site_backup, incoming_path,
        inspect_backup, save_incoming,
    )

    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()

    if request.form.get('confirm') == '1':
        incoming = request.form.get('incoming') or ''
        mode = request.form.get('mode') or 'new'
        try:
            path = incoming_path(incoming)
            result = import_site_backup(
                path,
                target_site_id=site.id if mode == 'overwrite' else None,
                mode=mode, created_by=_current_user_id())
        except (BackupError, ValueError) as e:
            flash(_gettext('导入失败：{}').format(e), 'danger')
            return _render_backups(site)
        finally:
            discard_incoming(incoming)

        _invalidate_all()
        flash(_gettext('备份导入完成，站点 ID {}').format(result['site_id']),
              'success')
        for warning in result['warnings'][:5]:
            flash(warning, 'warning')
        return redirect(url_for('admin.site_index'))

    upload = request.files.get('file')
    if upload is None or not upload.filename:
        flash(_gettext('请选择要导入的 ZIP 备份文件'), 'danger')
        return redirect(url_for('admin.site_backups', sid=site.id))
    if not upload.filename.lower().endswith('.zip'):
        flash(_gettext('只支持 .zip 格式的站点备份'), 'danger')
        return redirect(url_for('admin.site_backups', sid=site.id))

    incoming = save_incoming(upload)
    try:
        summary = inspect_backup(incoming_path(incoming))
    except BackupError as e:
        discard_incoming(incoming)
        flash(_gettext('备份文件校验失败：{}').format(e), 'danger')
        return redirect(url_for('admin.site_backups', sid=site.id))

    mode = request.form.get('mode') or 'new'
    if mode not in ('new', 'overwrite', 'rename'):
        mode = 'new'
    return _render_backups(site, pending={
        'incoming': incoming, 'summary': summary, 'mode': mode})


@admin_bp.route('/sites/<int:sid>/backups/delete', methods=['POST'])
@permission_required('site:manage')
def site_backup_delete(sid: int) -> Response:
    from ....services.site_backup import BackupError, delete_site_backup

    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    filename = request.form.get('filename') or ''
    try:
        delete_site_backup(site.id, filename, operator_id=_current_user_id())
    except (BackupError, ValueError) as e:
        flash(str(e), 'danger')
    else:
        flash(_gettext('备份已删除：{}').format(filename), 'success')
    return redirect(url_for('admin.site_backups', sid=site.id))


@admin_bp.route('/sites/backups/download')
@permission_required('site:manage')
def site_backup_download() -> Response:
    from ....services.site_backup import DOWNLOAD_MAX_AGE, backup_path

    token = request.args.get('token') or ''
    serializer = URLSafeTimedSerializer(
        cast(str | bytes, current_app.secret_key), salt='site-backup')
    try:
        payload = serializer.loads(token, max_age=DOWNLOAD_MAX_AGE)
    except (BadSignature, SignatureExpired):
        abort(403)
    try:
        path = backup_path(int(payload['site_id']), payload['filename'])
    except (KeyError, TypeError, ValueError):
        abort(403)
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, as_attachment=True,
                     download_name=payload['filename'])



__all__ = ['_backup_token', '_render_backups', 'site_backups', 'site_backup_export', 'site_backup_import', 'site_backup_delete', 'site_backup_download']
