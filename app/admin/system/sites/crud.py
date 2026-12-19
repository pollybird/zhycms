"""站点管理 · crud（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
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

@admin_bp.route('/sites')
@permission_required('site:manage')
def site_index() -> str:
    sites = Site.query.filter_by(is_deleted=False).order_by(
        Site.sort_order.desc(), Site.id.asc()).all()
    # 各站点内容量（用于删除前提示）
    counts: dict[Any, int] = {}
    try:
        for sid, cnt in db.session.query(
                Column.site_id, db.func.count(Column.id)).filter(
                Column.is_deleted == False).group_by(Column.site_id).all():  # noqa: E712
            counts[sid] = cnt
    except SQLAlchemyError as e:
        current_app.logger.warning('统计站点栏目数失败，删除提示将不含内容量：%s', e)
        counts = {}
    return render_template('admin/system/sites.html', sites=sites,
                           counts=counts, current_site_id=current_site_id(),
                           recycle_count=_recycle_count(),
                           assignable_roles=_assignable_roles(),
                           assignable_users=_assignable_users())


@admin_bp.route('/sites/<int:sid>/deploy')
@permission_required('site:manage')
def site_deploy(sid: int) -> str:
    """只读展示站点部署所需的 nginx 片段与证书状态，不修改服务器配置。"""
    from ....models.setting import Setting
    from ....services.site_deploy import render_site_block, site_hostnames
    from ....services.site_ssl import check_site_certificate

    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    base_domain = Setting.get('site_url') or ''
    try:
        max_mb = int(Setting.get('upload_single_max_size_mb', '10') or 10)
    except (TypeError, ValueError):
        max_mb = 10

    config_text = ''
    config_error = None
    try:
        config_text = render_site_block(
            site, base_domain=base_domain, upload_max_mb=max_mb)
    except ValueError as e:
        config_error = str(e)

    hosts = site_hostnames(site, base_domain)
    certificate = check_site_certificate(site, base_domain=base_domain)

    return render_template(
        'admin/system/site_deploy.html', site=site,
        config_text=config_text, config_error=config_error,
        server_names=' '.join(hosts) or '_', base_domain=base_domain,
        certificate=certificate, current_site_id=current_site_id())


@admin_bp.route('/sites/metrics')
@permission_required('system:settings', any_of=['site:manage'])
def site_metrics() -> str:
    """展示各站点资源占用，并按阈值标记告警行。"""
    from flask_login import current_user
    from ....models.setting import Setting
    from ....services.site_metrics import (collect_site_metrics, format_bytes,
                                          format_number)
    from ....sites import accessible_sites

    refresh = request.args.get('refresh') == '1'

    def _threshold(key: str, default: int = 0) -> int:
        try:
            return int(Setting.get(key, default) or 0)
        except (TypeError, ValueError):
            return default

    article_warn = _threshold('site_metric_article_warn', 5000)
    cache_warn = _threshold('site_metric_cache_warn', 20000)
    disk_warn = _threshold('site_metric_disk_warn_mb', 2048) * 1024 * 1024
    disk_limit = _threshold('site_metric_disk_limit_mb', 0) * 1024 * 1024

    raw: list[tuple[Site, dict[str, Any]]] = []
    for site in accessible_sites(current_user):
        raw.append((site, collect_site_metrics(site.id, refresh=refresh)))

    total_articles = sum(m['article_count'] for _, m in raw)
    total_disk = sum(m['disk_bytes'] for _, m in raw)

    rows: list[dict[str, Any]] = []
    warn_sites = 0
    for site, metrics in raw:
        reasons: list[str] = []
        if article_warn and metrics['article_count'] > article_warn:
            reasons.append(_gettext('文章数超过 %(n)s', n=article_warn))
        if (cache_warn and metrics['cache_entries'] is not None
                and metrics['cache_entries'] > cache_warn):
            reasons.append(_gettext('缓存条目超过 %(n)s', n=cache_warn))
        if disk_warn and metrics['disk_bytes'] > disk_warn:
            reasons.append(_gettext('磁盘占用超过 %(n)s MB',
                                    n=disk_warn // (1024 * 1024)))
        danger = bool(disk_limit and metrics['disk_bytes'] > disk_limit)

        if danger:
            row_class = 'table-danger'
        elif reasons:
            row_class = 'table-warning'
        else:
            row_class = ''
        if row_class:
            warn_sites += 1

        percent = (metrics['disk_bytes'] / total_disk * 100) if total_disk else 0
        rows.append({
            'site': site,
            'article_count': format_number(metrics['article_count']),
            'view_count': format_number(metrics['view_count']),
            'cache_entries': format_number(metrics['cache_entries']),
            'disk': format_bytes(metrics['disk_bytes']),
            'percent': f'{percent:.1f}%',
            'reasons': reasons,
            'row_class': row_class,
            'danger': danger,
        })

    return render_template(
        'admin/system/site_metrics.html', rows=rows,
        site_count=len(rows),
        total_articles=format_number(total_articles),
        total_disk=format_bytes(total_disk),
        warn_sites=warn_sites,
        thresholds={
            'article': article_warn,
            'cache': cache_warn,
            'disk_mb': disk_warn // (1024 * 1024),
            'disk_limit_mb': disk_limit // (1024 * 1024),
        },
        current_site_id=current_site_id())


@admin_bp.route('/sites/create', methods=['GET', 'POST'])
@permission_required('site:manage')
def site_create() -> Response | str:
    if request.method == 'POST':
        errors, data = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('admin/system/site_form.html', site=None,
                                   form=request.form, themes=_theme_slugs())
        site = Site(is_default=False)
        domains = data.pop('domains', [])
        for k, v in data.items():
            setattr(site, k, v)
        db.session.add(site)
        try:
            db.session.flush()
            sync_site_domains(site, domains)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            flash(_gettext('创建站点失败：{}').format(e), 'danger')
            return render_template('admin/system/site_form.html', site=None,
                                   form=request.form, themes=_theme_slugs())
        _invalidate_all()
        audit_log(OP_CREATE, MODULE_SITE, target_id=site.id, target_name=site.name,
                  detail={'slug': site.slug, 'domain': site.domain,
                          'subdomain': site.subdomain, 'domains': domains})
        flash(_gettext('站点「{}」创建成功').format(site.name), 'success')
        return redirect(url_for('admin.site_index'))

    return render_template('admin/system/site_form.html', site=None,
                           form={}, themes=_theme_slugs())


@admin_bp.route('/sites/<int:sid>/edit', methods=['GET', 'POST'])
@permission_required('site:manage')
def site_edit(sid: int) -> Response | str:
    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    if request.method == 'POST':
        old_status = site.status
        errors, data = _validate(request.form, site=site)
        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('admin/system/site_form.html', site=site,
                                   form=request.form, themes=_theme_slugs())
        domains = data.pop('domains', [])
        for k, v in data.items():
            setattr(site, k, v)
        try:
            sync_site_domains(site, domains)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            flash(_gettext('保存站点失败：{}').format(e), 'danger')
            return render_template('admin/system/site_form.html', site=site,
                                   form=request.form, themes=_theme_slugs())
        _invalidate_all()
        audit_log(OP_UPDATE, MODULE_SITE, target_id=site.id, target_name=site.name,
                  detail={'slug': site.slug, 'domain': site.domain,
                          'subdomain': site.subdomain, 'domains': domains,
                          'status': site.status, 'theme': site.theme})
        flash(_gettext('站点「{}」已保存').format(site.name), 'success')
        if old_status != site.status:
            _emit_site_status(site, old_status)
        return redirect(url_for('admin.site_index'))

    return render_template('admin/system/site_form.html', site=site,
                           form={}, themes=_theme_slugs())


@admin_bp.route('/sites/<int:sid>/delete', methods=['POST'])
@permission_required('site:manage')
def site_delete(sid: int) -> Response:
    from ....services.site_clone import move_site_to_recycle

    site = Site.query.filter_by(id=sid, is_deleted=False).first_or_404()
    if site.id == DEFAULT_SITE_ID or site.is_default:
        flash(_gettext('默认站点不可删除'), 'danger')
        return redirect(url_for('admin.site_index'))
    try:
        record = move_site_to_recycle(site, deleted_by=_current_user_id())
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('admin.site_index'))

    _invalidate_all()
    if session.get(SESSION_KEY) == site.id:
        session.pop(SESSION_KEY, None)
    flash(_gettext('站点「{}」已移入回收站，可在 {} 前恢复').format(
        site.name, record.purge_at.strftime('%Y-%m-%d')), 'success')
    return redirect(url_for('admin.site_index'))


@admin_bp.route('/sites/switch', methods=['POST'])
def site_switch() -> Response:
    """后台切换当前站点：写 session['admin_site_id'] 后回到来源页。"""
    from flask_login import current_user
    raw: Any = request.form.get('site_id') or request.args.get('site_id')
    try:
        sid = int(raw)
    except (TypeError, ValueError):
        flash(_gettext('站点参数不合法'), 'danger')
        return redirect(request.referrer or url_for('admin.dashboard'))
    site = Site.query.filter_by(id=sid, is_deleted=False).first()
    if site is None:
        flash(_gettext('站点不存在'), 'danger')
        return redirect(request.referrer or url_for('admin.dashboard'))
    if not can_access_site(current_user, site.id):
        flash(_gettext('无权访问该站点'), 'danger')
        return redirect(request.referrer or url_for('admin.dashboard'))
    session[SESSION_KEY] = site.id
    invalidate_site_cache()
    flash(_gettext('已切换到站点「{}」').format(site.name), 'success')
    return redirect(request.referrer or url_for('admin.dashboard'))


@admin_bp.route('/sites/ssl')
@permission_required('system:settings', any_of=['site:manage'])
def site_ssl_status() -> str:
    from flask_login import current_user
    from ....sites import accessible_sites
    from ....services.site_ssl import check_expiring_certificates

    summary = check_expiring_certificates(sites=accessible_sites(current_user))
    return render_template('admin/system/site_ssl.html', summary=summary,
                           current_site_id=current_site_id())



__all__ = ['site_index', 'site_deploy', 'site_metrics', 'site_create', 'site_edit', 'site_delete', 'site_switch', 'site_ssl_status']
