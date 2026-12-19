"""站点管理 · helpers（v3.3.6 自 app/admin/system/sites.py 拆出）。"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

from flask import (render_template, redirect, url_for, request, flash, session,
                   current_app, abort, jsonify, send_file)
from flask_babel import gettext as _gettext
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

if TYPE_CHECKING:
    from ....models.rbac import Role
    from ....models.user import User


SLUG_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{1,49}$')
SUBDOMAIN_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}$')
_PLUGIN_SITE_TABLES = (
    ('表单', 'forms'), ('友情链接', 'friend_links'), ('产品', 'products'),
    ('招聘职位', 'recruit_jobs'), ('轮播组', 'banner_groups'),
    ('轮播图', 'banners'), ('会员', 'members'),
    # v3.2.2：教程、页面构建、上传索引、第三方绑定
    ('教程分类', 'tutorial_categories'), ('教程', 'tutorials'),
    ('页面构建', 'builder_pages'), ('上传文件', 'uploaded_files'),
    ('第三方绑定', 'member_oauths'),
)
CLONE_ASYNC_TOTAL = 5000
CLONE_ASYNC_COLUMNS = 500

def _theme_slugs() -> list[str]:
    try:
        return [r['slug'] for r in list_theme_records()]
    except (OSError, ValueError) as e:
        current_app.logger.warning('读取主题列表失败，站点表单仅保留全局主题：%s', e)
        return []


def _clean(value: str | None) -> str:
    return (value or '').strip()


def _validate(
    data: Any, site: Site | None = None
) -> tuple[list[str], dict[str, Any]]:
    """校验站点表单，返回 (errors: list, cleaned: dict)。"""
    errors: list[str] = []
    name = _clean(data.get('name'))
    slug = _clean(data.get('slug')).lower()
    domain = Site.normalize_host(data.get('domain'))
    subdomain = Site.normalize_host(data.get('subdomain'))
    extra_domains, domain_errors = parse_domain_lines(data.get('domains'))
    errors.extend(domain_errors)
    if domain and domain in extra_domains:
        extra_domains = [d for d in extra_domains if d != domain]
        errors.append(_gettext('附加域名不能与主域名相同：{}').format(domain))
    status = _clean(data.get('status')) or 'open'
    theme = _clean(data.get('theme'))

    if not name:
        errors.append(_gettext('站点名称不能为空'))
    if not SLUG_RE.match(slug):
        errors.append(_gettext('站点标识只能包含小写字母/数字/连字符/下划线，长度 2-50 位'))
    if domain and not Site.is_valid_domain(domain):
        errors.append(_gettext('域名格式不合法（示例：www.example.com）'))
    if subdomain and not SUBDOMAIN_RE.match(subdomain):
        errors.append(_gettext('子域标签格式不合法（示例：news）'))
    if status not in ('open', 'closed'):
        status = 'open'
    if theme and theme not in _theme_slugs():
        errors.append(_gettext('主题目录不存在：themes/{}').format(theme))

    # v3.2.1：sort_order 表单层解析，非法值给出提示并兜底 0（不再延迟到 DB 报错）
    sort_raw = _clean(data.get('sort_order'))
    try:
        sort_order = int(sort_raw) if sort_raw else 0
    except ValueError:
        errors.append(_gettext('排序值必须为整数'))
        sort_order = 0

    # 唯一性校验（排除自身）
    if slug:
        q = Site.query.filter_by(slug=slug)
        if site is not None:
            q = q.filter(Site.id != site.id)
        if q.first() is not None:
            errors.append(_gettext('站点标识已被占用：{}').format(slug))
    # v3.3.4：主域名与附加域名统一做全局唯一校验（其它站点主域名/附加域名）
    errors.extend(validate_domain_ownership(
        ([domain] if domain else []) + extra_domains,
        site.id if site is not None else None))
    # v3.3.4：子域标签按“所属域名作用域”唯一（www.a.com 与 www.b.com 可共存）
    if subdomain:
        scope_error = validate_subdomain_scope(
            subdomain, ([domain] if domain else []) + extra_domains,
            site.id if site is not None else None)
        if scope_error:
            errors.append(scope_error)

    cleaned: dict[str, Any] = {
        'name': name,
        'slug': slug,
        'domain': domain or None,
        'subdomain': subdomain or None,
        'domains': extra_domains,
        'status': status,
        'theme': theme or None,
        'seo_title': _clean(data.get('seo_title'))[:255] or None,
        'seo_keywords': _clean(data.get('seo_keywords'))[:255] or None,
        'seo_description': _clean(data.get('seo_description'))[:500] or None,
        'sort_order': sort_order,
    }
    return errors, cleaned


def _emit_site_status(site: Site, old_status: str) -> None:
    """v3.2.12：站点启停状态变化后发射 Webhook 事件。"""
    try:
        from ....services.webhook import emit as webhook_emit
        webhook_emit('site.status_changed', site.id, {
            'site_id': site.id, 'from': old_status, 'to': site.status})
    except Exception as e:
        current_app.logger.warning('Webhook 事件发射失败：%s', e)


def _invalidate_all() -> None:
    """站点变更后：失效请求级站点缓存 + 清前台整页缓存。"""
    invalidate_site_cache()
    invalidate_site_domain_cache()
    try:
        from ....utils.helpers import purge_cache_prefix
        purge_cache_prefix()
    except Exception as e:
        current_app.logger.warning('站点变更后清空前台缓存失败：%s', e)


def _site_content_counts(site_id: int) -> dict[str, int]:
    """统计站点下的内容量（核心内容 + 已安装插件的 site_id 表）。

    删除站点前用于拦截，避免软删除站点后留下无法访问的孤儿内容。
    """
    counts: dict[str, int] = {}
    n: Any
    try:
        for label, model in (('栏目', Column), ('文章', Article), ('碎片', Fragment)):
            n = db.session.query(model).filter(model.site_id == site_id).count()
            if n:
                counts[label] = n
        insp = inspect(db.engine)
        for label, table in _PLUGIN_SITE_TABLES:
            if not insp.has_table(table):
                continue
            try:
                n = db.session.execute(
                    text(f'SELECT COUNT(*) FROM {table} WHERE site_id = :sid'),
                    {'sid': site_id}).scalar()
            except SQLAlchemyError:
                # 旧版插件表尚未迁移出 site_id：跳过该表，不影响其余统计
                continue
            if n:
                counts[label] = n
    except SQLAlchemyError as e:
        current_app.logger.warning('统计站点 %s 内容量失败：%s', site_id, e)
        return {}
    return counts


def _recycle_count() -> int:
    from ....models.site_recycle import SiteRecycleBin
    try:
        return SiteRecycleBin.query.filter(
            SiteRecycleBin.restored_at.is_(None)).count()
    except SQLAlchemyError:
        return 0


def _assignable_roles() -> list[Role]:
    from ....services.user_service import assignable_site_roles
    try:
        return assignable_site_roles()
    except SQLAlchemyError:
        return []


def _assignable_users() -> list[User]:
    from ....models.user import User
    try:
        return User.query.filter_by(is_deleted=False).order_by(
            User.username.asc()).all()
    except SQLAlchemyError:
        return []


def _current_user_id() -> int | None:
    from flask_login import current_user
    return getattr(current_user, 'id', None)


def _is_super_user() -> bool:
    from flask_login import current_user
    return bool(getattr(current_user, 'is_super', False))




__all__ = ['_theme_slugs', '_clean', '_validate', '_emit_site_status', '_invalidate_all', '_site_content_counts', '_recycle_count', '_assignable_roles', '_assignable_users', '_current_user_id', '_is_super_user', 'SLUG_RE', 'SUBDOMAIN_RE', '_PLUGIN_SITE_TABLES', 'CLONE_ASYNC_TOTAL', 'CLONE_ASYNC_COLUMNS']
