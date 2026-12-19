"""前台视图 · health（v3.3.6 自 app/frontend/views.py 拆出）。"""
from __future__ import annotations

import hmac
import os
import re
import time
from datetime import datetime
from typing import Any
from functools import wraps
from urllib.parse import urlencode

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, session, current_app, jsonify, send_from_directory
)

from ...extensions import db
from ...models.column import Column, ColumnField
from ...models.article import Article, ArticleFieldValue
from ...models.fragment import Fragment
# 自定义表单 v2.3.0 起转为内置插件 plugins/form，前台 /form/<slug> 路由由插件蓝本提供
from ...models.setting import Setting
from ...models.workflow import STATUS_PUBLISHED
from ...utils.themes import (
    theme_template, get_column_template, get_active_theme,
    THEMES_DIR, THEME_SLUG_RE,
)
from ...utils.captcha import generate_captcha
from ...utils.helpers import safe_int
from ...sites import current_site_id, current_site
from .. import frontend_bp

from .helpers import *

def _health_detail_visible() -> bool:
    """v3.3.6 安全：``/healthz?detail=1`` 的全量详情只对可信调用方开放。

    历史版本对匿名请求直接回显 ``cms_version``、``db_dialect``、缓存/限流/
    调度器的实现与站点 ID。这些是选型指纹：拿到「3.3.0 + sqlite + memory
    限流」就能去 CHANGELOG 里对准那个版本已知的漏洞，连扫版本号都省了。

    判定顺序：后台登录态 → 运维 token → 配置显式放开。
    """
    from flask_login import current_user

    if getattr(current_user, 'is_authenticated', False):
        return True
    if current_app.config.get('ZHYCMS_HEALTH_DETAIL_PUBLIC'):
        return True
    expected = current_app.config.get('ZHYCMS_HEALTH_TOKEN') or ''
    if not expected:
        return False
    supplied = request.headers.get('X-Health-Token') or request.args.get('token') or ''
    return bool(supplied) and hmac.compare_digest(supplied, expected)


@frontend_bp.route('/healthz')
def healthz() -> Any:
    from sqlalchemy import text

    detail = str(request.args.get('detail') or '').lower() in ('1', 'true', 'yes')
    db_ok = True
    try:
        db.session.execute(text('SELECT 1'))
    except Exception as e:
        db_ok = False
        current_app.logger.warning('健康检查数据库探测失败：%s', e)

    if not detail:
        # 保持轻量：默认只探测数据库，语义与旧版本一致
        if db_ok:
            return '{"status":"ok"}', 200, {'Content-Type': 'application/json'}
        return '{"status":"error"}', 503, {'Content-Type': 'application/json'}

    if not _health_detail_visible():
        # 只回状态：足够做探活与告警，不构成版本/栈指纹
        payload: dict[str, Any] = {
            'status': 'ok' if db_ok else 'error',
            'database': 'ok' if db_ok else 'error',
            'detail': 'restricted',
        }
        import json
        return json.dumps(payload, ensure_ascii=False), (200 if db_ok else 503), {
            'Content-Type': 'application/json'}

    from ...services.runtime_guard import check_runtime
    from ...sites import current_site, current_site_id, SESSION_KEY

    runtime = current_app.config.get('ZHYCMS_RUNTIME_INFO') or check_runtime(current_app)
    redis_state = 'disabled'
    redis_conn = current_app.config.get('JWT_BLOCKLIST_REDIS')
    redis_flavor = current_app.config.get('ZHYCMS_REDIS_FLAVOR')
    if redis_conn is not None:
        try:
            redis_conn.ping()
            redis_state = 'ok'
            # v3.3.0：启动时未识别到后端类型时，此处按需补识别
            if not redis_flavor:
                from ...services.redis_backend import describe as _describe_redis
                redis_flavor = _describe_redis(redis_conn)['flavor']
        except Exception as e:
            redis_state = 'error'
            current_app.logger.warning('健康检查 Redis 探测失败：%s', e)
    redis_flavor = redis_flavor or 'disabled'

    sid = current_site_id()
    site = current_site()
    if sid == 0:
        resolved_by = 'default'
    elif session.get(SESSION_KEY) == sid:
        resolved_by = 'session'
    else:
        resolved_by = 'domain'

    payload = {
        'status': 'ok' if db_ok else 'error',
        'cms_version': Setting.CMS_VERSION,
        'database': 'ok' if db_ok else 'error',
        'db_dialect': (current_app.config.get('ZHYCMS_DB_DIALECT')
                       or db.engine.dialect.name),
        'redis': redis_state,
        'redis_flavor': redis_flavor,
        'cache': runtime.get('cache_backend', 'unknown'),
        'limiter': runtime.get('limiter_backend', 'unknown'),
        'scheduler': runtime.get('scheduler', 'unknown'),
        'workers': runtime.get('workers', 1),
        'site': {
            'id': sid,
            'status': getattr(site, 'status', None),
            'resolved_by': resolved_by,
        },
    }
    import json
    return json.dumps(payload, ensure_ascii=False), (200 if db_ok else 503), {
        'Content-Type': 'application/json'}



__all__ = ['_health_detail_visible', 'healthz']
