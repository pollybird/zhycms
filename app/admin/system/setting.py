"""系统设置：网站全局、SEO、上传配置、个人资料、密码、登录日志。
升级点（对应模块5/6/7/8）：
  - 登录安全：登录失败次数/锁定时间/异地IP提醒 + 自定义后台路由即时生效
  - 上传安全：MIME二次校验、单文件MB限制、图片压缩质量/缩略图/去重开关
  - 消息通知：邮件 SMTP + 企业微信 Webhook 配置
  - SEO高级：伪静态开关、sitemap更新频率/优先级、robots自定义文本、默认图片ALT、缓存开关+TTL
  - 备份周期：直接复用 app/admin/backup.py 的 setting_backup_save POST 路由
"""
from __future__ import annotations

from datetime import datetime
import os
import re
from typing import Any, cast
from urllib.parse import urlparse

from flask import (
    render_template, redirect, url_for, request, flash, abort, current_app,
    session, jsonify,
)
from flask_babel import gettext as _gettext
from werkzeug.wrappers import Response
from flask_login import current_user

from ...extensions import db
from ...models.user import User, LoginLog
from ...models.setting import Setting
from ...models.site import Site
from ...services.user_service import log_visible_site_ids
from ...utils.helpers import admin_required, permission_required, audit_log, clear_content_cache
from ...utils.uploads import save_upload_file
from ...utils.themes import list_theme_templates
from ...utils.admin_prefix import load_admin_prefix, validate_prefix, save_admin_prefix
# v3.4.1：反向代理层数（访问来源识别）的解析与缓存失效
from ...core.proxy import (
    MAX_TRUSTED_PROXY_COUNT, proxy_diagnostics, reset_proxy_cache,
)
from ...utils.password_policy import (
    DEFAULT_MIN_LENGTH, MIN_LENGTH_LOWER, MIN_LENGTH_UPPER,
    get_password_policy,
)
from ...models.audit import (
    OP_CONFIG_CHANGE, OP_UPDATE, MODULE_SETTING,
)
from .. import admin_bp


# ============================================================
# 工具：触发后台动态路由即时生效（调用 app.__init__._register_dynamic_admin_rules）
# ============================================================

def _rebuild_admin_rules_now() -> None:
    """保存路由前缀后立刻重建，而不必等下一次请求。"""
    try:
        from app.core.admin_urls import _register_dynamic_admin_rules
        _register_dynamic_admin_rules(cast(Any, current_app)._get_current_object())
    except Exception:
        current_app.logger.exception('rebuild dynamic admin rules failed')


def _onoff(name: str) -> str:
    return 'on' if request.form.get(name) == 'on' else 'off'


# v3.1.10 VULN-014：CORS 来源逐项格式（http(s)://host[:port]）
_CORS_ORIGIN_RE = re.compile(r'^https?://[A-Za-z0-9][A-Za-z0-9.\-]*(?::\d{1,5})?$')


def _validate_cors_origins(raw: str | None) -> str:
    """校验 CORS 允许来源串。返回空串表示合法，否则为错误提示。

    拒绝 `*` 通配符与 `null`，逐项必须是 http(s)://host[:port]。
    """
    if not raw:
        return ''
    for item in raw.split(','):
        origin = item.strip()
        if not origin:
            continue
        if origin == '*':
            return _gettext('CORS 不允许使用 * 通配符，请填写明确域名（如 https://a.example.com）')
        if origin.lower() == 'null':
            return _gettext('CORS 不允许配置 null 来源')
        if not _CORS_ORIGIN_RE.match(origin):
            return _gettext('CORS 来源格式非法：{0}（应为 http(s)://域名[:端口]）').format(origin)
    return ''


def _int_safe(name: str, default: int = 0) -> int:
    try:
        return int(request.form.get(name) or default)
    except (TypeError, ValueError):
        return default


# ============ 网站设置（需要 system:settings）============

@admin_bp.route('/settings/site', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_site() -> Response | str:
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        for key in ('site_name', 'site_subtitle', 'site_close_reason',
                    'footer_copyright', 'site_status'):
            val = (request.form.get(key) or '').strip()
            if key == 'site_status':
                val = val or 'open'
            old = Setting.get(key)
            if old != val:
                Setting.set(key, val)
                changed[key] = val

        # v3.4.0：前台前端栈（主题升级灰度 / 故障回退，按站点生效）
        stack = (request.form.get('frontend_ui_stack') or '').strip()
        if stack in ('auto', 'legacy', 'modern') and Setting.get('frontend_ui_stack') != stack:
            Setting.set('frontend_ui_stack', stack)
            changed['frontend_ui_stack'] = stack

        # v3.2.0 站群：会员归属模式（全局键，仅超管可改）
        if current_user.is_super:
            scope = (request.form.get('member_scope') or '').strip()
            if scope in ('shared', 'isolated') and Setting.get('member_scope') != scope:
                Setting.set('member_scope', scope)
                changed['member_scope'] = scope

        # LOGO
        logo_file = request.files.get('site_logo')
        if logo_file and logo_file.filename:
            # v3.1.2 M4：SVG 仅在 upload_allow_svg=on 时允许上传，且 save_upload_file
            # 内会做内容嗅探（拒绝 <script>/onload=/href="javascript:"/<foreignObject）
            # 与 512KB 大小上限。默认 off，杜绝存储型 XSS 向量。
            logo_exts = ['jpg', 'jpeg', 'png', 'gif', 'webp']
            if Setting.get('upload_allow_svg') == 'on':
                logo_exts.append('svg')
            rel, url, err = save_upload_file(logo_file, sub_dir='site',
                                             allowed_exts=logo_exts)
            if err:
                flash(_gettext('LOGO 上传失败：{0}').format(err), 'danger')
            else:
                Setting.set('site_logo', url)
                changed['site_logo'] = url
        elif request.form.get('site_logo_remove') == 'on':
            Setting.set('site_logo', '')
            changed['site_logo'] = ''

        db.session.commit()
        clear_content_cache()
        flash(_gettext('网站设置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'site', 'changed_keys': list(changed.keys())})
        return redirect(url_for('admin.setting_site'))

    return render_template('admin/setting/site.html',
                           settings=Setting.get_dict())


# ============ SEO 默认 + SEO 高级（伪静态/sitemap/robots/缓存/图片ALT）============

@admin_bp.route('/settings/seo', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_seo() -> Response | str:
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        for key in ('seo_title', 'seo_keywords', 'seo_description'):
            val = (request.form.get(key) or '').strip()
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        db.session.commit()
        clear_content_cache()
        flash(_gettext('SEO 默认配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'seo', 'changed_keys': list(changed.keys())})
        return redirect(url_for('admin.setting_seo'))
    return render_template('admin/setting/seo.html', settings=Setting.get_dict())


@admin_bp.route('/settings/seo-advanced', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_seo_advanced() -> Response | str:
    """SEO高级：伪静态开关、sitemap更新频率/优先级、robots自定义文本、缓存开关+TTL、图片默认ALT。"""
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        # 伪静态
        for key in ('seo_rewrite_enable',):
            val = _onoff(key)
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        # sitemap changefreq / priority
        # v3.4.1：priority 属 sitemap 协议 0.0–1.0，历史默认值曾误写为 6.0，
        # 这里补服务端校验，避免再次写入协议外取值（下拉框之外的 POST 也能挡住）
        for key in ('seo_sitemap_changefreq_column', 'seo_sitemap_changefreq_article',
                    'seo_sitemap_priority_column', 'seo_sitemap_priority_article'):
            val = (request.form.get(key) or '').strip()
            if key.startswith('seo_sitemap_priority_') and val:
                try:
                    priority = float(val)
                except ValueError:
                    priority = -1.0
                if not 0.0 <= priority <= 1.0:
                    flash(_gettext('sitemap 优先级只能是 0.0–1.0 之间的小数'), 'danger')
                    return redirect(url_for('admin.setting_seo_advanced'))
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        # robots 自定义文本
        val = request.form.get('seo_robots_custom') or ''
        if Setting.get('seo_robots_custom') != val:
            Setting.set('seo_robots_custom', val)
            changed['seo_robots_custom'] = val
        # 默认图片 ALT
        val = (request.form.get('seo_image_alt_default') or '').strip()
        if Setting.get('seo_image_alt_default') != val:
            Setting.set('seo_image_alt_default', val)
            changed['seo_image_alt_default'] = val
        # 缓存
        for key in ('cache_enable',):
            val = _onoff(key)
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        for key in ('cache_ttl_index', 'cache_ttl_column', 'cache_ttl_article'):
            val = str(max(0, _int_safe(key, default=600)))
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        db.session.commit()
        clear_content_cache()
        flash(_gettext('SEO 高级配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'seo_advanced', 'changed': changed})
        return redirect(url_for('admin.setting_seo_advanced'))
    settings = Setting.get_dict()
    # TTL 回显成整数
    for k in ('cache_ttl_index', 'cache_ttl_column', 'cache_ttl_article'):
        try:
            settings[k] = int(settings.get(k, 600))
        except (TypeError, ValueError):
            settings[k] = 600
    return render_template('admin/setting/seo_advanced.html', settings=settings)


# ============ 上传基础 + 上传扩展（模块6）============

@admin_bp.route('/settings/upload', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_upload() -> Response | str:
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        try:
            max_size = int(request.form.get('upload_max_size') or 0)
            val = str(max_size * 1024)
        except ValueError:
            flash(_gettext('文件大小必须是数字'), 'danger')
            return redirect(url_for('admin.setting_upload'))
        if Setting.get('upload_max_size') != val:
            Setting.set('upload_max_size', val)
            changed['upload_max_size_kb'] = max_size
        val = (request.form.get('upload_allowed_exts') or '').strip()
        if Setting.get('upload_allowed_exts') != val:
            Setting.set('upload_allowed_exts', val)
            changed['upload_allowed_exts'] = val
        db.session.commit()
        flash(_gettext('上传基础配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'upload', 'changed': changed})
        return redirect(url_for('admin.setting_upload'))

    settings = Setting.get_dict()
    try:
        settings['upload_max_size_kb'] = int(settings.get('upload_max_size', 0)) // 1024
    except ValueError:
        settings['upload_max_size_kb'] = 10240
    return render_template('admin/setting/upload.html', settings=settings)


@admin_bp.route('/settings/upload-security', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_upload_security() -> Response | str:
    """模块6上传安全：MIME、单文件MB、压缩、缩略图、去重。"""
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        # 开关类
        for key in ('upload_enable_mime_check', 'upload_image_auto_compress',
                    'upload_image_thumb_enable', 'upload_enable_dedup',
                    'upload_allow_svg'):
            val = _onoff(key)
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        # 数值类
        # upload_single_max_size_mb：MB
        mb_val = max(0, _int_safe('upload_single_max_size_mb', default=10))
        val = str(mb_val)
        if Setting.get('upload_single_max_size_mb') != val:
            Setting.set('upload_single_max_size_mb', val)
            changed['upload_single_max_size_mb'] = val
        # 图片压缩质量 0-100
        q = min(100, max(1, _int_safe('upload_image_compress_quality', default=80)))
        val = str(q)
        if Setting.get('upload_image_compress_quality') != val:
            Setting.set('upload_image_compress_quality', val)
            changed['upload_image_compress_quality'] = val
        # 缩略图宽度 px
        w = max(50, _int_safe('upload_image_thumb_width', default=300))
        val = str(w)
        if Setting.get('upload_image_thumb_width') != val:
            Setting.set('upload_image_thumb_width', val)
            changed['upload_image_thumb_width'] = val
        db.session.commit()
        flash(_gettext('上传安全与图片优化配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'upload_security', 'changed': changed})
        return redirect(url_for('admin.setting_upload_security'))
    settings = Setting.get_dict()
    for k, d in (('upload_single_max_size_mb', 10),
                 ('upload_image_compress_quality', 80),
                 ('upload_image_thumb_width', 300)):
        try:
            settings[k] = int(settings.get(k, d))
        except (TypeError, ValueError):
            settings[k] = d
    return render_template('admin/setting/upload_security.html', settings=settings)


# ============ 后台安全（模块5：登录锁定 + 自定义后台前缀即时生效）============

# v3.1.8 F-001：CSP 白名单指令键（与 app.__init__._CSP_EXTRA_SOURCES 对应）
_CSP_SETTING_KEYS = (
    'security_csp_script_src',
    'security_csp_style_src',
    'security_csp_img_src',
    'security_csp_font_src',
    'security_csp_connect_src',
    'security_csp_media_src',
    'security_csp_frame_src',
)

_CSP_HOST_RE = re.compile(
    r'^[A-Za-z0-9]([A-Za-z0-9\-]*[A-Za-z0-9])?'
    r'(\.[A-Za-z0-9]([A-Za-z0-9\-]*[A-Za-z0-9])?)*$')


def _validate_csp_sources(raw: str) -> tuple[bool, str]:
    """校验 CSP 白名单文本（每行一个源）。返回 (ok, 错误消息)。

    允许的源形式：
      - ``https://cdn.example.com`` / ``http://host:8080``（可带路径）
      - ``*.example.com`` 或 ``https://*.example.com``（子域通配）
    拒绝：裸 ``*``、非 http(s) scheme（data:/javascript: 等）、userinfo、
    query/fragment、含空格或引号的非法值。
    """
    for lineno, line in enumerate(raw.splitlines(), 1):
        src = line.strip()
        if not src:
            continue
        if any(c in src for c in (' ', '\t', '"', "'")):
            return False, '第 {0} 行包含非法字符（空格/引号）: {1}'.format(lineno, src)
        if src == '*':
            return False, '第 {0} 行不允许裸 * 通配，请使用 *.example.com 形式'.format(lineno)
        # 裸 *.example.com 形式
        if src.startswith('*.'):
            if not _CSP_HOST_RE.match(src[2:]):
                return False, '第 {0} 行通配主机名非法: {1}'.format(lineno, src)
            continue
        try:
            parsed = urlparse(src)
        except ValueError:
            return False, '第 {0} 行 URL 解析失败: {1}'.format(lineno, src)
        if parsed.scheme not in ('http', 'https'):
            return False, '第 {0} 行仅允许 http/https 协议: {1}'.format(lineno, src)
        if parsed.username or parsed.password:
            return False, '第 {0} 行不允许包含用户信息: {1}'.format(lineno, src)
        if parsed.query or parsed.fragment:
            return False, '第 {0} 行不允许包含 query/fragment: {1}'.format(lineno, src)
        host = parsed.hostname or ''
        if host.startswith('*.'):
            host = host[2:]
        if not host or not _CSP_HOST_RE.match(host):
            return False, '第 {0} 行主机名非法: {1}'.format(lineno, src)
    return True, ''


@admin_bp.route('/settings/security', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_security() -> Response | str:
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        # 1. 自定义路由前缀（即时生效）
        prefix = request.form.get('admin_prefix') or ''
        if prefix:
            ok, result = validate_prefix(prefix)
            if not ok:
                flash(result, 'danger')
                return redirect(url_for('admin.setting_security'))
            old_prefix = load_admin_prefix()
            save_admin_prefix(result)
            if old_prefix != result:
                changed['admin_prefix'] = (old_prefix, result)
                _rebuild_admin_rules_now()
                flash(_gettext('后台路由已即时切换为 /{0}/ ，新地址立即可用，旧地址同步失效。').format(result), 'success')
            else:
                flash(_gettext('后台路由未变（仍为 /{0}/）。').format(result), 'info')
        # 2. 登录安全：失败次数/锁定分钟/异地IP提醒
        max_fail = max(3, min(50, _int_safe('login_max_fail', default=5)))
        lock_min = max(1, min(600, _int_safe('login_lock_minutes', default=10)))
        if Setting.get('login_max_fail') != str(max_fail):
            Setting.set('login_max_fail', str(max_fail))
            changed['login_max_fail'] = max_fail
        if Setting.get('login_lock_minutes') != str(lock_min):
            Setting.set('login_lock_minutes', str(lock_min))
            changed['login_lock_minutes'] = lock_min
        val = _onoff('login_abnormal_city_alert')
        if Setting.get('login_abnormal_city_alert') != val:
            Setting.set('login_abnormal_city_alert', val)
            changed['login_abnormal_city_alert'] = val
        # 3. 密码复杂度策略（v3.2.4，仅超级管理员可调整，全局生效）
        policy_min = None
        if current_user.is_super:
            policy_min = max(MIN_LENGTH_LOWER, min(
                MIN_LENGTH_UPPER,
                _int_safe('password_min_length', default=DEFAULT_MIN_LENGTH)))
            policy_values = {
                'password_min_length': str(policy_min),
                'password_require_upper': _onoff('password_require_upper'),
                'password_require_lower': _onoff('password_require_lower'),
                'password_require_digit': _onoff('password_require_digit'),
                'password_require_special': _onoff('password_require_special'),
            }
            for key, value in policy_values.items():
                if Setting.get(key) != value:
                    Setting.set(key, value)
                    changed[key] = value
        # 4. CSP 第三方源白名单（v3.1.8 F-001）：整体校验，失败不落库并提示行号
        from app.utils.admin_prefix import load_admin_prefix as _lap
        csp_values: dict[str, str] = {}
        for key in _CSP_SETTING_KEYS:
            raw = request.form.get(key)
            if raw is None:
                continue
            ok, err = _validate_csp_sources(raw)
            if not ok:
                flash(_gettext('CSP 白名单校验失败（{0}）：{1}').format(key, err), 'danger')
                return redirect('/' + _lap() + '/settings/security')
            # 规范化：去空行、逐行 strip
            csp_values[key] = '\n'.join(
                line.strip() for line in raw.splitlines() if line.strip())
        for key, value in csp_values.items():
            if Setting.get(key) != value:
                Setting.set(key, value)
                changed[key] = value or '(清空)'
        # 5. 访问来源识别（v3.4.1）：前置代理层数。留空表示不启用（直连部署），
        #    便于没有技术人员的老站点在后台直接配置，无需改环境变量。
        raw_proxy = (request.form.get('trusted_proxy_count') or '').strip()
        proxy_value = ''
        if raw_proxy:
            try:
                proxy_count = int(raw_proxy)
            except ValueError:
                proxy_count = -1
            if proxy_count < 0 or proxy_count > MAX_TRUSTED_PROXY_COUNT:
                flash(_gettext('前置代理层数需为 0–{0} 的整数（留空表示不启用）').format(
                    MAX_TRUSTED_PROXY_COUNT), 'danger')
                return redirect('/' + _lap() + '/settings/security')
            proxy_value = str(proxy_count)
        if (Setting.get('trusted_proxy_count') or '') != proxy_value:
            Setting.set('trusted_proxy_count', proxy_value)
            changed['trusted_proxy_count'] = proxy_value or '(留空)'
            # 立即失效解析缓存，保存后的下一次请求就按新层数识别访客 IP
            reset_proxy_cache(cast(Any, current_app)._get_current_object())
        db.session.commit()
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'security', 'changed': changed})
        if 'admin_prefix' not in changed:
            flash(_gettext('登录安全配置已保存'), 'success')
        if policy_min is not None and policy_min < 8:
            flash(_gettext('密码最低位数低于 8 位，已按您的设置保存，请注意账号安全风险。'),
                  'warning')
        # 若改变了前缀，url_for 在本次请求中使用的旧 URL adapter 已与新 url_map 不匹配，
        # 直接字面量拼新前缀下的 security 设置页 URL，避免 BuildError。
        return redirect('/' + _lap() + '/settings/security')

    settings = Setting.get_dict()
    for k, d in (('login_max_fail', 5), ('login_lock_minutes', 10)):
        try:
            settings[k] = int(settings.get(k, d))
        except (TypeError, ValueError):
            settings[k] = d
    return render_template('admin/setting/security.html',
                           admin_prefix=load_admin_prefix(), settings=settings,
                           password_policy=get_password_policy(),
                           proxy_diag=proxy_diagnostics())


# ============ 消息通知（模块7）============

@admin_bp.route('/settings/notify', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_notify() -> Response | str:
    """模块7：消息通知配置（邮件 + 企业微信 Webhook）。"""
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        # 总开关
        val = _onoff('form_notify_enable')
        if Setting.get('form_notify_enable') != val:
            Setting.set('form_notify_enable', val)
            changed['form_notify_enable'] = val
        # 渠道选择（用逗号分隔 email,wework）
        channels_raw = request.form.getlist('form_notify_channels[]')
        channels = ','.join(channels_raw) if channels_raw else ''
        if Setting.get('form_notify_channels') != channels:
            Setting.set('form_notify_channels', channels)
            changed['form_notify_channels'] = channels
        # 邮件 SMTP
        for key in ('notify_email_smtp_host', 'notify_email_sender_name',
                    'notify_email_sender_address', 'notify_email_receivers'):
            val = (request.form.get(key) or '').strip()
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        for key in ('notify_email_smtp_port',):
            val = str(_int_safe(key, default=465))
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        val = _onoff('notify_email_smtp_ssl')
        if Setting.get('notify_email_smtp_ssl') != val:
            Setting.set('notify_email_smtp_ssl', val)
            changed['notify_email_smtp_ssl'] = val
        for key in ('notify_email_smtp_user',):
            val = (request.form.get(key) or '').strip()
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        # 密码单独处理（未变更不覆写为空）
        pwd = request.form.get('notify_email_smtp_password') or ''
        if pwd:
            if Setting.get('notify_email_smtp_password') != pwd:
                Setting.set('notify_email_smtp_password', pwd)
                changed['notify_email_smtp_password'] = '***changed***'
        # 企业微信
        for key in ('notify_wework_webhook', 'notify_wework_mentioned_mobiles'):
            val = (request.form.get(key) or '').strip()
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        db.session.commit()
        flash(_gettext('消息通知配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'notify', 'changed_keys': list(changed.keys())})
        return redirect(url_for('admin.setting_notify'))
    return render_template('admin/setting/notify.html', settings=Setting.get_dict())


# ============ 内容 API（v2.2.0）============

@admin_bp.route('/settings/api', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_api() -> Response | str:
    """内容 API：总开关、鉴权模式、JWT、接口缓存 TTL、跨域白名单、速率限制。"""
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        for key in ('api_enable',):
            val = _onoff(key)
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        # Token：留空表示公开只读（旧鉴权方式）
        val = (request.form.get('api_token') or '').strip()
        if Setting.get('api_token') != val:
            Setting.set('api_token', val)
            changed['api_token'] = '已设置' if val else '已清空（公开访问）'
        val = str(max(0, _int_safe('api_cache_ttl', default=60)))
        if Setting.get('api_cache_ttl') != val:
            Setting.set('api_cache_ttl', val)
            changed['api_cache_ttl'] = val
        # v3.1.10 VULN-014：新保存的 CORS 来源拒绝 * 通配符与非法格式
        val = (request.form.get('api_cors_origins') or '').strip()
        cors_err = _validate_cors_origins(val)
        if cors_err:
            flash(cors_err, 'danger')
            return redirect(url_for('admin.setting_api'))
        if Setting.get('api_cors_origins') != val:
            Setting.set('api_cors_origins', val)
            changed['api_cors_origins'] = val

        # v2.6.3：API 鉴权模式（token / jwt / both）
        val = (request.form.get('api_auth_mode') or 'both').strip().lower()
        if val not in ('token', 'jwt', 'both'):
            val = 'both'
        if Setting.get('api_auth_mode') != val:
            Setting.set('api_auth_mode', val)
            changed['api_auth_mode'] = val

        # v2.6.3：JWT 密钥（可重新生成）
        val = (request.form.get('jwt_secret_key') or '').strip()
        if request.form.get('jwt_regenerate') == '1':
            import secrets
            val = secrets.token_urlsafe(32)
            changed['jwt_secret_key'] = '已重新生成'
        if Setting.get('jwt_secret_key') != val:
            Setting.set('jwt_secret_key', val)
            if 'jwt_secret_key' not in changed:
                changed['jwt_secret_key'] = '已更新'
        # JWT 过期时间
        val = str(max(1, min(1440, _int_safe('jwt_access_expires_minutes', default=15))))
        if Setting.get('jwt_access_expires_minutes') != val:
            Setting.set('jwt_access_expires_minutes', val)
            changed['jwt_access_expires_minutes'] = val
        val = str(max(1, min(365, _int_safe('jwt_refresh_expires_days', default=7))))
        if Setting.get('jwt_refresh_expires_days') != val:
            Setting.set('jwt_refresh_expires_days', val)
            changed['jwt_refresh_expires_days'] = val

        # v2.6.3：速率限制
        val = _onoff('api_rate_limit_enable')
        if Setting.get('api_rate_limit_enable') != val:
            Setting.set('api_rate_limit_enable', val)
            changed['api_rate_limit_enable'] = val
        val = str(max(1, min(1000, _int_safe('api_rate_limit_login', default=5))))
        if Setting.get('api_rate_limit_login') != val:
            Setting.set('api_rate_limit_login', val)
            changed['api_rate_limit_login'] = val
        val = str(max(1, min(10000, _int_safe('api_rate_limit_read', default=120))))
        if Setting.get('api_rate_limit_read') != val:
            Setting.set('api_rate_limit_read', val)
            changed['api_rate_limit_read'] = val

        # v3.2.11：内容写端点（默认关闭，开启后仅 Bearer JWT）
        val = _onoff('api_write_enable')
        if Setting.get('api_write_enable') != val:
            Setting.set('api_write_enable', val)
            changed['api_write_enable'] = val
        val = str(max(1, min(10000, _int_safe('api_rate_limit_write', default=30))))
        if Setting.get('api_rate_limit_write') != val:
            Setting.set('api_rate_limit_write', val)
            changed['api_rate_limit_write'] = val

        db.session.commit()
        flash(_gettext('内容 API 配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'api', 'changed': changed})
        return redirect(url_for('admin.setting_api'))

    settings = Setting.get_dict()
    try:
        settings['api_cache_ttl'] = int(settings.get('api_cache_ttl', 60))
    except (TypeError, ValueError):
        settings['api_cache_ttl'] = 60
    for k in ('jwt_access_expires_minutes', 'jwt_refresh_expires_days',
              'api_rate_limit_login', 'api_rate_limit_read',
              'api_rate_limit_write'):
        try:
            settings[k] = int(settings.get(k, Setting.DEFAULTS.get(k, '0')))
        except (TypeError, ValueError):
            settings[k] = 0
    # v3.1.10 VULN-014：存量配置含 * 时仅 UI 告警，不清空（避免运行时断跨域）
    cors_has_wildcard = any(
        item.strip() == '*'
        for item in (settings.get('api_cors_origins') or '').split(',')
    )
    return render_template('admin/setting/api.html', settings=settings,
                           cors_has_wildcard=cors_has_wildcard)


# ============ 国际化（v2.3.0 Flask-Babel）============

# 后台切换器可选项（首版仅 zh/en，扩展仅需追加映射）
# 注意：N_=lazy_gettext，仅让 pybabel 抽取 msgid，运行时在模板里再用 gettext 翻译
from flask_babel import lazy_gettext as N_  # noqa: F401
_LOCALE_OPTIONS = [
    ('zh', N_('中文')),
    ('en', 'English'),
    ('ja', N_('日本語')),
    ('ko', N_('한국어')),
]
# 运行时真实原文 label（模板 label|code 成对，不能直接把 lazy string 当 key）
_LOCALE_OPTIONS_PLAIN = [
    ('zh', '中文'),
    ('en', 'English'),
    ('ja', '日本語'),
    ('ko', '한국어'),
]


@admin_bp.route('/set-locale')
@admin_required
def set_locale() -> Response:
    """切换后台语种：写 session['locale'] 后重定向回 next。

    任何已登录后台用户均可切换自己的语种（非 system:settings 权限）。
    """
    lang = request.args.get('lang')
    next_url = request.args.get('next') or '/'
    # 安全修复（v2.4.1）：仅允许站内相对路径，防开放重定向
    if (not next_url.startswith('/')
            or next_url.startswith('//')
            or next_url.startswith('/\\')):
        next_url = '/'
    available = [c.strip() for c in
                 (Setting.get('i18n_available_locales') or 'zh').split(',')
                 if c.strip()]
    if lang and lang in available:
        session['locale'] = lang
    return redirect(next_url)


@admin_bp.route('/settings/i18n', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_i18n() -> Response | str:
    """国际化：总开关、默认语种、可用语种清单。"""
    if request.method == 'POST':
        changed: dict[str, Any] = {}
        val = '1' if request.form.get('i18n_enable') == 'on' else '0'
        if Setting.get('i18n_enable') != val:
            Setting.set('i18n_enable', val)
            changed['i18n_enable'] = val
        val = (request.form.get('i18n_default_locale') or 'zh').strip()
        if val not in dict(_LOCALE_OPTIONS_PLAIN):
            val = 'zh'
        if Setting.get('i18n_default_locale') != val:
            Setting.set('i18n_default_locale', val)
            changed['i18n_default_locale'] = val
        codes = request.form.getlist('i18n_available_locales')
        val = ','.join(c.strip() for c in codes if c.strip()) or 'zh'
        if Setting.get('i18n_available_locales') != val:
            Setting.set('i18n_available_locales', val)
            changed['i18n_available_locales'] = val
        db.session.commit()
        flash(_gettext('国际化配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'i18n', 'changed': changed})
        return redirect(url_for('admin.setting_i18n'))

    settings = Setting.get_dict()
    available = [c.strip() for c in
                 (settings.get('i18n_available_locales') or 'zh').split(',')
                 if c.strip()]
    return render_template('admin/setting/i18n.html', settings=settings,
                           locale_options=_LOCALE_OPTIONS,
                           available=available)


# ============ 搜索设置（v2.4.0）============

@admin_bp.route('/settings/search', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_search() -> Response | str:
    """全文搜索：引擎选择、Meilisearch 配置、索引重建。"""
    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'rebuild':
            # 后台异步重建：请求立即返回，页面轮询进度，避免文章量大时超时
            from ...utils.search import start_rebuild
            started, message = start_rebuild(
                cast(Any, current_app)._get_current_object())
            flash(message, 'success' if started else 'warning')
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'search', 'action': 'rebuild_index',
                       'started': started})
            return redirect(url_for('admin.setting_search'))
        changed: dict[str, Any] = {}
        val = (request.form.get('search_engine') or 'tantivy').strip()
        if val not in ('tantivy', 'meilisearch', 'sql'):
            val = 'tantivy'
        if Setting.get('search_engine') != val:
            Setting.set('search_engine', val)
            changed['search_engine'] = val
        for key in ('search_meili_url', 'search_meili_key'):
            val = (request.form.get(key) or '').strip()
            if key == 'search_meili_url' and val:
                # v3.1.9 VULN-011：校验服务地址格式（允许内网 Meilisearch）
                from ...utils.url_safety import assert_http_url
                try:
                    assert_http_url(val)
                except ValueError as e:
                    flash(_gettext('Meilisearch 地址无效：%(err)s') % {'err': str(e)},
                          'danger')
                    return redirect(url_for('admin.setting_search'))
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        for key in ('search_index_on_save', 'search_highlight'):
            val = _onoff(key)
            if Setting.get(key) != val:
                Setting.set(key, val)
                changed[key] = val
        val = str(max(1, _int_safe('search_results_per_page', default=20)))
        if Setting.get('search_results_per_page') != val:
            Setting.set('search_results_per_page', val)
            changed['search_results_per_page'] = val
        db.session.commit()
        clear_content_cache()
        flash(_gettext('搜索配置已保存'), 'success')
        if changed:
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'search', 'changed': changed})
        return redirect(url_for('admin.setting_search'))
    settings = Setting.get_dict()
    # 健康检查
    from ...utils.search import health as _health, get_rebuild_status
    ok, message = _health()
    return render_template('admin/setting/search.html',
                           settings=settings, health_ok=ok, health_msg=message,
                           rebuild_status=get_rebuild_status())


@admin_bp.route('/settings/search/rebuild-status')
@permission_required('system:settings')
def setting_search_rebuild_status() -> Response:
    """后台索引重建进度（供搜索设置页轮询）。"""
    from ...utils.search import get_rebuild_status
    return jsonify(get_rebuild_status())


# ============ 编辑设置（v3.1.5）============

@admin_bp.route('/settings/editor', methods=['GET', 'POST'])
@permission_required('system:settings')
def setting_editor() -> Response | str:
    """后台编辑器默认模式：ckeditor / markdown（仅影响新建内容）。"""
    from ...constants import Editor
    if request.method == 'POST':
        val = (request.form.get('editor_default_mode') or '').strip()
        if val not in Editor.MODES:
            val = Editor.MODE_CKEDITOR
        if Setting.get('editor_default_mode') != val:
            Setting.set('editor_default_mode', val)
            db.session.commit()
            audit_log(OP_CONFIG_CHANGE, MODULE_SETTING, None, None,
                      {'category': 'editor', 'changed': {'editor_default_mode': val}})
        flash(_gettext('编辑设置已保存'), 'success')
        return redirect(url_for('admin.setting_editor'))
    from ...utils.markdown_render import is_available as _md_available
    return render_template('admin/setting/editor.html',
                           current_mode=Setting.get_editor_default_mode(),
                           md_available=_md_available())


# ============ Redis 缓存配置（v2.5.0）============

@admin_bp.route('/settings/redis')
@permission_required('system:settings')
def setting_redis() -> str:
    """Redis 缓存运行状态（v2.5.0，只读）。

    v3.2.6：Redis 为平台级基础设施，仅超级管理员可查看。
    自动检测：环境变量 REDIS_URL 有值且 Redis 可达 → 已启用；
    否则未启用，提示用户安装 Redis 并设置环境变量。
    不提供手动开关——Redis 后端在应用启动时初始化，运行时不可切换。
    """
    if not current_user.is_super:
        abort(403)
    env_redis_url = os.environ.get('REDIS_URL', '').strip()
    # 当前运行时状态
    runtime_active = bool(current_app.config.get('SESSION_TYPE') == 'redis')
    # 检测 Redis 可达性（用于未启用时给出原因）
    redis_reachable = False
    redis_error = ''
    redis_flavor = 'unknown'
    redis_version = None
    if env_redis_url:
        try:
            import redis as _redis
            conn = _redis.from_url(env_redis_url, decode_responses=False)
            conn.ping()
            redis_reachable = True
            # v3.3.0：展示实际后端类型（openAMDC / Redis）与版本
            from ...services.redis_backend import describe as _describe_redis
            meta = _describe_redis(conn)
            redis_flavor = meta['flavor']
            redis_version = meta['version']
        except Exception as e:
            # 探测失败仅影响页面提示，不阻断设置页
            current_app.logger.warning('Redis 连通性探测失败：%s', e)
            redis_error = str(e)
    redis_flavor_label = {
        'openamdc': 'openAMDC',
        'redis': 'Redis',
    }.get(redis_flavor, _gettext('未知'))
    return render_template('admin/setting/redis.html',
                           env_redis_url=env_redis_url,
                           runtime_active=runtime_active,
                           redis_reachable=redis_reachable,
                           redis_error=redis_error,
                           redis_flavor=redis_flavor,
                           redis_flavor_label=redis_flavor_label,
                           redis_version=redis_version)


# ============ 个人资料 / 密码 ============

@admin_bp.route('/profile', methods=['GET', 'POST'])
@admin_required
def profile() -> Response | str:
    if request.method == 'POST':
        user = current_user
        old_nick = user.nickname
        old_email = user.email
        user.nickname = (request.form.get('nickname') or '').strip()
        user.email = (request.form.get('email') or '').strip()
        db.session.commit()
        flash(_gettext('个人资料已更新'), 'success')
        if old_nick != user.nickname or old_email != user.email:
            audit_log(OP_UPDATE, MODULE_SETTING, user.id, user.username,
                      {'action': 'profile',
                       'nickname': (old_nick, user.nickname),
                       'email': (old_email, user.email)})
        return redirect(url_for('admin.profile'))
    return render_template('admin/setting/profile.html', user=current_user)


@admin_bp.route('/password', methods=['GET', 'POST'])
@admin_required
def password() -> Response | str:
    if request.method == 'POST':
        user = current_user
        old_pwd = request.form.get('old_password') or ''
        new_pwd = request.form.get('new_password') or ''
        confirm_pwd = request.form.get('confirm_password') or ''

        if not user.check_password(old_pwd):
            flash(_gettext('原密码错误'), 'danger')
            return redirect(url_for('admin.password'))
        # v3.1.10 VULN-015：后台新密码策略（12 位 + 四类字符）
        from ...utils.password_policy import validate_password
        ok, msg = validate_password(new_pwd)
        if not ok:
            flash(msg, 'danger')
            return redirect(url_for('admin.password'))
        if new_pwd != confirm_pwd:
            flash(_gettext('两次输入的新密码不一致'), 'danger')
            return redirect(url_for('admin.password'))

        user.set_password(new_pwd)
        # 修改密码清除锁定状态
        user.login_fail_count = 0
        user.locked_until = None
        db.session.commit()
        flash(_gettext('密码修改成功'), 'success')
        audit_log(OP_UPDATE, MODULE_SETTING, user.id, user.username,
                  {'action': 'change_password'})
        return redirect(url_for('admin.password'))
    return render_template('admin/setting/password.html')


# ============ 登录日志 ============

@admin_bp.route('/logs')
@permission_required('system:audit_log')
def logs() -> str:
    page = max(int(request.args.get('page', 1)), 1)
    site_id = (request.args.get('site_id') or '').strip()
    scope_site_ids = log_visible_site_ids()

    query = LoginLog.query
    if scope_site_ids is not None:
        query = query.filter(LoginLog.site_id.in_(list(scope_site_ids)))
    if site_id.isdigit():
        query = query.filter_by(site_id=int(site_id))
    pagination = query.order_by(LoginLog.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    sites = (Site.active_sites() if scope_site_ids is None else
             Site.query.filter(Site.id.in_(list(scope_site_ids))).all())
    return render_template(
        'admin/setting/logs.html', logs=pagination.items, pagination=pagination,
        sites=sites, site_id=site_id)
