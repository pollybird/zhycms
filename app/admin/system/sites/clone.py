"""站点管理 · clone（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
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

CLONE_ASYNC_TOTAL = 5000
CLONE_ASYNC_COLUMNS = 500

@admin_bp.route('/sites/<int:sid>/clone', methods=['GET', 'POST'])
@permission_required('site:manage')
def site_clone(sid: int) -> Response | str:
    from ....services.site_clone import (
        CloneError, clone_site, estimate_clone_size, run_clone_job,
    )

    source = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    estimate = estimate_clone_size(source.id)
    if request.method != 'POST':
        return render_template(
            'admin/system/site_clone.html', source=source, estimate=estimate,
            form={}, themes=_theme_slugs(), job=None,
            current_site_id=current_site_id())

    errors, data = _validate(request.form)
    if errors:
        for e in errors:
            flash(e, 'danger')
        return render_template(
            'admin/system/site_clone.html', source=source, estimate=estimate,
            form=request.form, themes=_theme_slugs(), job=None,
            current_site_id=current_site_id())

    options = {
        'plugins': request.form.get('copy_plugins') == 'on',
        'builder': request.form.get('copy_builder') == 'on',
    }
    use_async = (estimate['total'] > CLONE_ASYNC_TOTAL
                 or estimate['columns'] > CLONE_ASYNC_COLUMNS)

    if use_async:
        from ....models.site_job import JOB_CLONE
        from ....services.site_jobs import create_job, start_background

        job = create_job(JOB_CLONE, payload={
            'source_site_id': source.id, 'target': data, 'options': options,
        }, created_by=_current_user_id())
        start_background(cast(Any, current_app)._get_current_object(), run_clone_job,
                         job.id, source.id, data, options)
        flash(_gettext('站点内容较多，已在后台克隆，可在本页查看进度'), 'info')
        return render_template(
            'admin/system/site_clone.html', source=source, estimate=estimate,
            form=request.form, themes=_theme_slugs(), job=job,
            current_site_id=current_site_id())

    try:
        result = clone_site(source.id, data, options=options)
    except CloneError as e:
        audit_log(OP_OTHER, MODULE_SITE, target_id=source.id,
                  target_name=source.name,
                  detail={'action': 'clone_failed', 'error': str(e)})
        flash(_gettext('克隆失败：{}').format(e), 'danger')
        return render_template(
            'admin/system/site_clone.html', source=source, estimate=estimate,
            form=request.form, themes=_theme_slugs(), job=None,
            current_site_id=current_site_id())

    _invalidate_all()
    counts = '、'.join(f'{k} {v}' for k, v in result['counts'].items())
    flash(_gettext('站点克隆完成（{}）').format(counts), 'success')
    return redirect(url_for('admin.site_index'))


@admin_bp.route('/sites/clone/jobs/<int:job_id>')
@permission_required('site:manage')
def site_clone_job(job_id: int) -> Response:
    from ....models.site_job import SiteJob
    from ....services.site_jobs import job_to_dict

    job = db.session.get(SiteJob, job_id)
    if job is None:
        abort(404)
    if (job.created_by and job.created_by != _current_user_id()
            and not _is_super_user()):
        abort(403)
    return jsonify(job_to_dict(job))



__all__ = ['site_clone', 'site_clone_job', 'CLONE_ASYNC_TOTAL', 'CLONE_ASYNC_COLUMNS']
