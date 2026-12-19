"""模块2：全量操作审计日志 —— 后台列表查看、关键词搜索、时间筛选、日志导出、定时清理。"""
from __future__ import annotations

import io
import csv
from datetime import datetime, timedelta

from flask import (
    render_template, redirect, url_for, request, flash, abort, send_file, current_app,
)
from flask_babel import gettext as _gettext
from werkzeug.wrappers import Response
from flask_login import current_user

from ...extensions import db
from ...models.audit import (
    AuditLog, OP_TYPE_CHOICES,
    MODULE_USER, MODULE_ROLE, MODULE_COLUMN, MODULE_ARTICLE, MODULE_FRAGMENT,
    MODULE_FORM, MODULE_FORM_SUBMISSION, MODULE_SETTING,
    MODULE_AUDIT, MODULE_BACKUP, MODULE_UPLOAD, MODULE_OTHER, MODULE_BUILDER,
    MODULE_SITE,
    OP_LOGIN, OP_LOGOUT, OP_CREATE, OP_UPDATE, OP_DELETE, OP_PUBLISH, OP_ARCHIVE,
    OP_REVIEW_PASS, OP_REVIEW_REJECT, OP_BATCH, OP_ROLLBACK, OP_CONFIG_CHANGE,
    OP_USER_MANAGE, OP_BACKUP_CREATE, OP_BACKUP_RESTORE, OP_EXPORT, OP_UPLOAD, OP_OTHER,
)
from ...models.setting import Setting
from ...models.site import Site
from ...services.user_service import log_visible_site_ids
from ...sites import DEFAULT_SITE_ID
from ...utils.helpers import permission_required, audit_log
from ...utils.db_utils import escape_like, LIKE_ESCAPE
from .. import admin_bp


MODULE_CHOICES = [
    (MODULE_USER, '用户管理'),
    (MODULE_ROLE, '角色权限'),
    (MODULE_COLUMN, '栏目管理'),
    (MODULE_ARTICLE, '文章管理'),
    (MODULE_FRAGMENT, '碎片管理'),
    # 友情链接模块已迁至 friend_link 插件（audit_modules 声明，启用后出现在筛选下拉）
    (MODULE_FORM, '表单配置'),
    (MODULE_FORM_SUBMISSION, '表单提交'),
    (MODULE_SETTING, '系统设置'),
    (MODULE_AUDIT, '审计日志'),
    (MODULE_BACKUP, '备份运维'),
    (MODULE_UPLOAD, '文件上传'),
    (MODULE_BUILDER, '页面构建'),
    (MODULE_SITE, '站点管理'),
    (MODULE_OTHER, '其他'),
]

OP_TYPE_LABELS = dict(OP_TYPE_CHOICES)
MODULE_LABELS = dict(MODULE_CHOICES)


@admin_bp.route('/audit-logs')
@permission_required('system:audit_log')
def audit_index() -> str:
    page = max(int(request.args.get('page', 1)), 1)
    keyword = (request.args.get('keyword') or '').strip()
    module = request.args.get('module', '')
    op_type = request.args.get('op_type', '')
    date_from = (request.args.get('date_from') or '').strip()
    date_to = (request.args.get('date_to') or '').strip()
    username = (request.args.get('username') or '').strip()
    site_id = (request.args.get('site_id') or '').strip()

    query = AuditLog.query
    scope_site_ids = log_visible_site_ids()
    if scope_site_ids is not None:
        query = query.filter(AuditLog.site_id.in_(list(scope_site_ids)))
    if site_id.isdigit():
        query = query.filter_by(site_id=int(site_id))
    if keyword:
        like = f'%{escape_like(keyword)}%'
        query = query.filter(db.or_(
            AuditLog.detail.like(like, escape=LIKE_ESCAPE),
            AuditLog.target_name.like(like, escape=LIKE_ESCAPE),
            AuditLog.username.like(like, escape=LIKE_ESCAPE),
            AuditLog.ip.like(like, escape=LIKE_ESCAPE),
        ))
    if username:
        query = query.filter(AuditLog.username.like(
            f'%{escape_like(username)}%', escape=LIKE_ESCAPE))
    if module:
        query = query.filter_by(module=module)
    if op_type:
        query = query.filter_by(op_type=op_type)
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(AuditLog.created_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            query = query.filter(AuditLog.created_at < dt_to)
        except ValueError:
            pass

    pagination = query.order_by(AuditLog.created_at.desc()).paginate(
        page=page, per_page=30, error_out=False
    )
    # 总条数概览
    total_count = query.order_by(None).count()
    # 详情人性化翻译用的 ID→名称映射
    from ...models.rbac import Role
    from ...models.column import Column
    audit_maps = {
        'roles': {r.id: r.name for r in Role.query.all()},
        'columns': {c.id: c.name for c in Column.query.filter_by(is_deleted=False).all()},
    }
    # v2.2.0：模块筛选下拉追加启用插件的审计模块（如 product→产品管理）
    try:
        from ...plugin_system import plugin_audit_modules
        module_choices = list(MODULE_CHOICES) + list(plugin_audit_modules())
    except Exception as e:
        # 插件隔离：插件审计模块加载失败时仅使用核心模块筛选项
        current_app.logger.warning('加载插件审计模块失败，使用核心模块筛选项：%s', e)
        module_choices = MODULE_CHOICES
    return render_template(
        'admin/audit/index.html',
        logs=pagination.items, pagination=pagination,
        keyword=keyword, module=module, op_type=op_type,
        date_from=date_from, date_to=date_to, username=username,
        module_choices=module_choices, op_type_choices=OP_TYPE_CHOICES,
        total_count=total_count, audit_maps=audit_maps,
        sites=(Site.active_sites() if scope_site_ids is None else
               Site.query.filter(Site.id.in_(list(scope_site_ids))).all()),
        site_id=site_id,
        default_site_id=DEFAULT_SITE_ID,
        op_labels=OP_TYPE_LABELS, module_labels=MODULE_LABELS,
    )


@admin_bp.route('/audit-logs/export')
@permission_required('system:audit_log')
def audit_export() -> Response:
    """导出审计日志为 CSV（Excel 可直接打开，UTF-8 BOM）。"""
    keyword = (request.args.get('keyword') or '').strip()
    module = request.args.get('module', '')
    op_type = request.args.get('op_type', '')
    date_from = (request.args.get('date_from') or '').strip()
    date_to = (request.args.get('date_to') or '').strip()
    username = (request.args.get('username') or '').strip()
    site_id = (request.args.get('site_id') or '').strip()
    fmt = (request.args.get('format') or 'csv').lower()

    query = AuditLog.query
    scope_site_ids = log_visible_site_ids()
    if scope_site_ids is not None:
        query = query.filter(AuditLog.site_id.in_(list(scope_site_ids)))
    if site_id.isdigit():
        query = query.filter_by(site_id=int(site_id))
    if keyword:
        like = f'%{escape_like(keyword)}%'
        query = query.filter(db.or_(
            AuditLog.detail.like(like, escape=LIKE_ESCAPE),
            AuditLog.target_name.like(like, escape=LIKE_ESCAPE),
            AuditLog.username.like(like, escape=LIKE_ESCAPE),
            AuditLog.ip.like(like, escape=LIKE_ESCAPE),
        ))
    if username:
        query = query.filter(AuditLog.username.like(
            f'%{escape_like(username)}%', escape=LIKE_ESCAPE))
    if module:
        query = query.filter_by(module=module)
    if op_type:
        query = query.filter_by(op_type=op_type)
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(AuditLog.created_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            query = query.filter(AuditLog.created_at < dt_to)
        except ValueError:
            pass

    # 最多导出 50,000 行，避免内存爆炸
    logs = query.order_by(AuditLog.created_at.desc()).limit(50000).all()
    site_names = {s.id: s.name for s in Site.active_sites()}

    if fmt == 'csv' or True:
        buf = io.StringIO()
        buf.write('\ufeff')  # UTF-8 BOM，Excel 正确识别中文
        writer = csv.writer(buf)
        writer.writerow(['操作时间', '站点', '账号', '昵称', '操作IP', '操作类型', '所属模块',
                         '目标ID', '目标名称', 'User-Agent', '操作详情'])
        for log in logs:
            writer.writerow([
                log.created_at.strftime('%Y-%m-%d %H:%M:%S') if log.created_at else '',
                site_names.get(log.site_id, str(log.site_id or 0)),
                log.username or '',
                log.nickname or '',
                log.ip or '',
                OP_TYPE_LABELS.get(log.op_type, log.op_type or ''),
                MODULE_LABELS.get(log.module, log.module or ''),
                log.target_id or '',
                log.target_name or '',
                (log.user_agent or '')[:200],
                (log.detail or '')[:5000],
            ])
        data = buf.getvalue().encode('utf-8')
        site_tag = f'site{site_id}' if site_id.isdigit() else 'all'
        filename = f'audit-{site_tag}-{datetime.now().strftime("%Y%m%d")}.csv'
        audit_log(OP_EXPORT, MODULE_AUDIT, None, None,
                  {'rows': len(logs), 'filename': filename, 'filters': {
                      'keyword': keyword, 'module': module, 'op_type': op_type,
                      'date_from': date_from, 'date_to': date_to,
                      'username': username, 'site_id': site_id
                  }})
        return send_file(
            io.BytesIO(data),
            mimetype='text/csv; charset=utf-8',
            as_attachment=True,
            download_name=filename,
        )


@admin_bp.route('/audit-logs/clean', methods=['POST'])
@permission_required('system:audit_log')
def audit_clean() -> Response:
    """手动清理审计日志：days>0 保留最近 N 天，days=0 清空全部。

    历史缺陷：前端表单字段名为 days，后端却读 keep_days，导致用户
    选择的清理范围被无视、永远按 Setting 默认值（90 天）清理；
    「清空全部」（days=0）也从未被处理。现两个名字都兼容。
    """
    raw = (request.form.get('days')
           or request.form.get('keep_days') or '').strip()
    try:
        keep_days = int(raw)
    except (TypeError, ValueError):
        try:
            keep_days = int(Setting.get('audit_log_keep_days', '90'))
        except ValueError:
            keep_days = 90
    if keep_days < 0:
        flash(_gettext('保留天数必须为非负整数'), 'danger')
        return redirect(url_for('admin.audit_index'))
    # keep_days=0 → cutoff 为当前时刻，等价于清空全部
    count = AuditLog.clean_expired(keep_days=keep_days,
                                   site_ids=log_visible_site_ids())
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.warning('审计日志清理提交失败，已回滚：%s', e)
        count = 0
    if keep_days == 0:
        flash(_gettext('已清空全部审计日志，共删除 {0} 条记录').format(count), 'success')
    else:
        flash(_gettext('已清理 {0} 天前的审计日志，共删除 {1} 条记录').format(keep_days, count), 'success')
    audit_log(OP_BATCH, MODULE_AUDIT, None, None,
              {'action': 'clear_all' if keep_days == 0 else 'clean_expired',
               'keep_days': keep_days, 'deleted_count': count})
    return redirect(url_for('admin.audit_index'))
