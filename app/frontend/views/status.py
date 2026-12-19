"""前台视图 · status（v3.3.6 自 app/frontend/views.py 拆出）。"""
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

def check_site_status() -> Any:
    """站点维护模式拦截（v3.2.1：提升为 app 级 before_request）。

    覆盖前台页面、内容 API 与插件前台蓝本；站点根文件、静态资源、
    healthz 探针与后台（admin/admin_auth）不受影响。
    """
    from ...utils.admin_prefix import load_admin_prefix

    # CORS 预检不能被 503 打断
    if request.method == 'OPTIONS':
        return None
    # 站点根文件与健康探针不受维护模式影响
    if request.endpoint in ('static', 'frontend.favicon', 'frontend.robots',
                            'frontend.sitemap', 'frontend.healthz'):
        return None
    # 后台（含插件后台路由）始终可访问
    if request.blueprint in ('admin', 'admin_auth'):
        return None
    admin_prefix = load_admin_prefix()
    if admin_prefix and request.path.startswith('/' + admin_prefix):
        return None

    site = current_site()
    closed = (site is not None and site.status == 'closed') or \
        Setting.get('site_status') == 'closed'
    if not closed:
        return None

    # 内容 API 返回统一 JSON 503，不返回 HTML 关闭页
    if request.path.startswith('/api/'):
        from ...api.views import api_err
        return api_err(503, '站点维护中，暂时无法访问', http=503)
    return render_template(theme_template('closed'), seo=_seo()), 503



__all__ = ['check_site_status']
