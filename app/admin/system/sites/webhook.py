"""站点管理 · webhook（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
from __future__ import annotations

import os
import re
from datetime import datetime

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
from ....models.webhook import WebhookSubscription, WebhookEvent

from .helpers import *

def _webhook_sub_or_404(sid: int) -> WebhookSubscription:
    return WebhookSubscription.query.filter_by(
        id=sid, site_id=current_site_id()).first_or_404()


def _webhook_validate_form() -> tuple[
    str | None, str | None, bool | None, str | None
]:
    """校验订阅表单，返回 (url, events_csv, enabled, error)。"""
    from ....services.webhook import EVENT_TYPES, validate_target_url
    url = (request.form.get('url') or '').strip()
    events = [e for e in request.form.getlist('events') if e in EVENT_TYPES]
    enabled = request.form.get('enabled') == 'on'
    if not url:
        return None, None, None, _gettext('接收地址必填')
    if not events:
        return None, None, None, _gettext('请至少选择一个事件类型')
    try:
        validate_target_url(url)
    except ValueError as e:
        return None, None, None, _gettext('接收地址未通过安全校验：{}').format(e)
    return url, ','.join(events), enabled, None


@admin_bp.route('/sites/webhooks')
@permission_required('site:manage')
def site_webhooks() -> str:
    subs = WebhookSubscription.query.filter_by(
        site_id=current_site_id()).order_by(WebhookSubscription.id.desc()).all()
    last_events = {s.id: s.deliveries.order_by(
        WebhookEvent.id.desc()).first() for s in subs}
    return render_template('admin/system/site_webhooks.html',
                           subs=subs, last_events=last_events)


@admin_bp.route('/sites/webhooks/create', methods=['GET', 'POST'])
@permission_required('site:manage')
def site_webhook_create() -> Response | str:
    from ....services.webhook import EVENT_TYPES
    if request.method == 'POST':
        url, events, enabled, error = _webhook_validate_form()
        if error:
            flash(error, 'danger')
        elif WebhookSubscription.query.filter_by(
                site_id=current_site_id(), url=url).first():
            flash(_gettext('该接收地址已存在订阅'), 'danger')
        else:
            sub = WebhookSubscription(site_id=current_site_id(), url=url,
                                      events=events, enabled=enabled)
            secret = WebhookSubscription.generate_secret()
            sub.set_secret(secret)
            db.session.add(sub)
            db.session.commit()
            audit_log(OP_CREATE, MODULE_SITE, target_id=sub.id, target_name=url,
                      detail={'action': 'webhook_create', 'events': events})
            flash(_gettext('Webhook 订阅已创建'), 'success')
            flash(_gettext('签名密钥（仅显示一次，请立即保存）：{}').format(secret),
                  'warning')
            return redirect(url_for('admin.site_webhooks'))
    return render_template('admin/system/site_webhook_form.html', sub=None,
                           event_types=EVENT_TYPES, form=request.form)


@admin_bp.route('/sites/webhooks/<int:sid>/edit', methods=['GET', 'POST'])
@permission_required('site:manage')
def site_webhook_edit(sid: int) -> Response | str:
    from ....services.webhook import EVENT_TYPES
    sub = _webhook_sub_or_404(sid)
    if request.method == 'POST':
        url, events, enabled, error = _webhook_validate_form()
        if error:
            flash(error, 'danger')
        else:
            duplicate = WebhookSubscription.query.filter(
                WebhookSubscription.site_id == current_site_id(),
                WebhookSubscription.url == url,
                WebhookSubscription.id != sub.id).first()
            if duplicate:
                flash(_gettext('该接收地址已存在订阅'), 'danger')
            else:
                sub.url, sub.events, sub.enabled = url, events, enabled
                db.session.commit()
                audit_log(OP_UPDATE, MODULE_SITE, target_id=sub.id,
                          target_name=url,
                          detail={'action': 'webhook_update', 'events': events,
                                  'enabled': enabled})
                flash(_gettext('Webhook 订阅已保存'), 'success')
                return redirect(url_for('admin.site_webhooks'))
    return render_template('admin/system/site_webhook_form.html', sub=sub,
                           event_types=EVENT_TYPES, form=request.form)


@admin_bp.route('/sites/webhooks/<int:sid>/rotate', methods=['POST'])
@permission_required('site:manage')
def site_webhook_rotate(sid: int) -> Response:
    sub = _webhook_sub_or_404(sid)
    secret = WebhookSubscription.generate_secret()
    sub.set_secret(secret)
    db.session.commit()
    audit_log(OP_UPDATE, MODULE_SITE, target_id=sub.id, target_name=sub.url,
              detail={'action': 'webhook_rotate_secret'})
    flash(_gettext('密钥已轮换，旧密钥立即失效'), 'success')
    flash(_gettext('新签名密钥（仅显示一次，请立即保存）：{}').format(secret),
          'warning')
    return redirect(url_for('admin.site_webhooks'))


@admin_bp.route('/sites/webhooks/<int:sid>/delete', methods=['POST'])
@permission_required('site:manage')
def site_webhook_delete(sid: int) -> Response:
    sub = _webhook_sub_or_404(sid)
    url = sub.url
    db.session.delete(sub)
    db.session.commit()
    audit_log(OP_DELETE, MODULE_SITE, target_id=sid, target_name=url,
              detail={'action': 'webhook_delete'})
    flash(_gettext('Webhook 订阅已删除'), 'success')
    return redirect(url_for('admin.site_webhooks'))


@admin_bp.route('/sites/webhooks/<int:sid>/test', methods=['POST'])
@permission_required('site:manage')
def site_webhook_test(sid: int) -> Response:
    from ....services.webhook import create_test_event
    sub = _webhook_sub_or_404(sid)
    event = create_test_event(sub)
    audit_log(OP_OTHER, MODULE_SITE, target_id=sub.id, target_name=sub.url,
              detail={'action': 'webhook_test', 'event_id': event.id})
    flash(_gettext('测试事件已生成，将由投递器在约 10 秒内发送'), 'success')
    return redirect(url_for('admin.site_webhook_events', subscription_id=sub.id))


@admin_bp.route('/sites/webhooks/events')
@permission_required('site:manage')
def site_webhook_events() -> str:
    from ....services.webhook import EVENT_TYPES
    query = WebhookEvent.query.filter_by(site_id=current_site_id())
    status = request.args.get('status') or ''
    event_type = request.args.get('event_type') or ''
    subscription_id = request.args.get('subscription_id', type=int)
    if status in (WebhookEvent.STATUS_PENDING, WebhookEvent.STATUS_DELIVERING,
                  WebhookEvent.STATUS_SUCCESS, WebhookEvent.STATUS_FAILED):
        query = query.filter_by(status=status)
    else:
        status = ''
    if event_type in EVENT_TYPES:
        query = query.filter_by(event_type=event_type)
    else:
        event_type = ''
    if subscription_id:
        query = query.filter_by(subscription_id=subscription_id)
    events = query.order_by(WebhookEvent.id.desc()).limit(100).all()
    return render_template('admin/system/site_webhook_events.html',
                           events=events, event_types=EVENT_TYPES,
                           status=status, event_type=event_type,
                           subscription_id=subscription_id)


@admin_bp.route('/sites/webhooks/events/<int:eid>/retry', methods=['POST'])
@permission_required('site:manage')
def site_webhook_event_retry(eid: int) -> Response:
    from ....services.webhook import retry_event
    event = retry_event(eid, site_id=current_site_id())
    if event is None:
        flash(_gettext('投递记录不存在'), 'danger')
    else:
        audit_log(OP_OTHER, MODULE_SITE, target_id=event.id,
                  target_name=event.event_type,
                  detail={'action': 'webhook_retry',
                          'replay_id': event.replay_id})
        flash(_gettext('已重新加入投递队列'), 'success')
    return redirect(request.referrer or url_for('admin.site_webhook_events'))



__all__ = ['_webhook_sub_or_404', '_webhook_validate_form', 'site_webhooks', 'site_webhook_create', 'site_webhook_edit', 'site_webhook_rotate', 'site_webhook_delete', 'site_webhook_test', 'site_webhook_events', 'site_webhook_event_retry']
