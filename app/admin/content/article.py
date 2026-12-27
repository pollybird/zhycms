"""模块3：内容发布工作流优化。
文章管理（列表栏目下的内容）升级点：
  - 四状态管理：草稿(draft)、待审核(review)、已发布(published)、已归档(archived)
  - 审核流程：提交待审核 → 审核员通过/驳回（带原因）
  - 版本快照：每次修改自动保存 ArticleVersion，支持列表查看 + 一键回滚
  - 批量操作：批量移动栏目、批量发布、批量归档、批量删除
  - RBAC：栏目专属权限 / 全局权限双轨校验
  - 审计日志：每次关键动作写入 AuditLog
"""
from __future__ import annotations

from typing import Any, cast

from flask import (
    render_template, redirect, url_for, request,
    flash, abort, jsonify, current_app
)
from werkzeug.wrappers import Response
from flask_babel import gettext as _gettext
from flask_login import current_user
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...constants import Editor
from ...models.column import Column, ColumnField
from ...models.article import Article
from ...models.setting import Setting
from ...utils.i18n_content import get_available_locales, get_default_locale
from ...models.workflow import (
    STATUS_DRAFT, STATUS_REVIEW, STATUS_PUBLISHED, STATUS_ARCHIVED,
    STATUS_CHOICES, ArticleVersion,
)
from ...utils.helpers import (
    permission_required, audit_log, clear_content_cache, safe_int,
)
from ...sites import current_site_id
from ...utils.db_utils import escape_like, LIKE_ESCAPE
from ...utils.search import reindex_article
from ...utils.word_import import convert_docx_to_html
from ...models.audit import (
    OP_CREATE, OP_UPDATE, OP_DELETE, OP_PUBLISH, OP_ARCHIVE,
    OP_BATCH, OP_ROLLBACK, MODULE_ARTICLE,
)
from ...services.article_service import save_article
from ...services.workflow_service import (
    ACTION_SUBMIT_REVIEW, ACTION_REVIEW_PASS, ACTION_REVIEW_REJECT,
    ACTION_PUBLISH, ACTION_ARCHIVE, can_transition, transition_article,
)
from .. import admin_bp


# ============================================================
# 工具
# ============================================================

def _col_or_404(cid: int) -> Column:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    if col.type != 'list':
        flash(_gettext('该栏目不是列表栏目，无法管理文章'), 'warning')
        abort(400) if False else None
    return col


def _build_tree_with_depth(
    columns: list[Column], parent_id: int | None = None, depth: int = 0
) -> list[Column]:
    result: list[Column] = []
    for col in columns:
        if col.parent_id == parent_id:
            col._depth = depth
            result.append(col)
            result.extend(_build_tree_with_depth(columns, col.id, depth + 1))
    return result


def _get_article(cid: int, aid: int) -> Article:
    """取文章并校验归属栏目与删除状态（工作流动作共用）。"""
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.column_id != col.id or article.is_deleted:
        abort(404)
    return article


def _run_transition(cid: int, aid: int, action: str) -> Response:
    """执行工作流动作并统一 flash 消息与重定向。"""
    article = _get_article(cid, aid)
    result = transition_article(
        article, action, user=current_user,
        reject_reason=request.form.get('reject_reason'),
    )
    for category, msg in result.messages:
        flash(msg, category)
    if result.redirect == 'edit':
        return redirect(url_for('admin.article_edit', cid=cid, aid=aid))
    return redirect(url_for('admin.article_index', cid=cid))


# ============================================================
# 列表（支持 4 状态过滤 + 关键词）
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles')
@permission_required('content:edit', column_id_arg='cid')
def article_index(cid: int) -> Response | str:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    if col.type != 'list':
        flash(_gettext('该栏目不是列表栏目，无法管理文章'), 'warning')
        return redirect(url_for('admin.column_index'))

    page = max(safe_int(request.args.get('page'), 1), 1)
    keyword = (request.args.get('keyword') or '').strip()
    status = request.args.get('status', '')

    query = Article.query.filter_by(column_id=cid, is_deleted=False, site_id=current_site_id())
    if keyword:
        # v3.1.9 VULN-010：转义 LIKE 通配符
        query = query.filter(Article.title.like(
            f'%{escape_like(keyword)}%', escape=LIKE_ESCAPE))
    # 工作流状态过滤优先，兼容旧的 enabled/disabled 参数
    if status in (STATUS_DRAFT, STATUS_REVIEW, STATUS_PUBLISHED, STATUS_ARCHIVED):
        query = query.filter_by(status=status)
    elif status == 'enabled':
        query = query.filter_by(is_enabled=True)
    elif status == 'disabled':
        query = query.filter_by(is_enabled=False)

    pagination = query.order_by(
        Article.sort_order.desc(), Article.created_at.desc()
    ).paginate(page=page, per_page=15, error_out=False)

    # 批量移动目标栏目：当前用户可见的列表栏目（树形带缩进）
    cols = Column.query.filter_by(type='list', is_deleted=False, site_id=current_site_id()).all()
    if not getattr(current_user, 'is_super', False):
        allowed = current_user.get_allowed_column_ids()
        if allowed is not None:
            cols = [c for c in cols if c.id in allowed]
    list_columns = _build_tree_with_depth(cols)

    return render_template(
        'admin/article/index.html',
        column=col, articles=pagination.items, pagination=pagination,
        keyword=keyword, status=status, status_choices=STATUS_CHOICES,
        list_columns=list_columns,
    )


# ============================================================
# 创建 / 编辑（加权限 + 版本快照 + 工作流字段）
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles/create', methods=['GET', 'POST'])
@permission_required('content:create', column_id_arg='cid')
def article_create(cid: int) -> Response | str:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    if col.type != 'list':
        flash(_gettext('该栏目不是列表栏目'), 'warning')
        return redirect(url_for('admin.column_index'))
    if col.is_parent:
        flash(_gettext('父栏目不能添加文章，请先选择或创建子栏目'), 'warning')
        return redirect(url_for('admin.column_index'))

    fields = col.fields.filter_by(is_deleted=False).order_by(ColumnField.sort_order.desc()).all()

    if request.method == 'POST':
        article, messages = save_article(
            None, col, fields,
            form_data=request.form, files_data=request.files,
            current_user=current_user,
        )
        for category, msg in messages:
            flash(msg, category)
        if article is None:
            return redirect(url_for('admin.article_create', cid=cid))
        return redirect(url_for('admin.article_index', cid=cid))

    return render_template(
        'admin/article/form.html',
        column=col, article=None, fields=fields,
        status_choices=STATUS_CHOICES, default_status=STATUS_DRAFT,
        trans_locales=[l for l in get_available_locales() if l != get_default_locale()],
        default_locale=get_default_locale(),
        default_editor_mode=Setting.get_editor_default_mode(),
    )


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/edit', methods=['GET', 'POST'])
@permission_required('content:edit', column_id_arg='cid')
def article_edit(cid: int, aid: int) -> Response | str:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    # v3.4.1：字段值改为按需加载，编辑表单会逐字段取值，这里一次性批量取回
    article = Article.query.options(
        selectinload(cast(Any, Article.field_values))
    ).filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.column_id != col.id or article.is_deleted:
        abort(404)

    fields = col.fields.filter_by(is_deleted=False).order_by(ColumnField.sort_order.desc()).all()

    if request.method == 'POST':
        updated, messages = save_article(
            article, col, fields,
            form_data=request.form, files_data=request.files,
            current_user=current_user,
        )
        for category, msg in messages:
            flash(msg, category)
        if updated is None:
            return redirect(url_for('admin.article_edit', cid=cid, aid=aid))
        return redirect(url_for('admin.article_index', cid=cid))

    # 读取历史版本列表
    versions = ArticleVersion.query.filter_by(article_id=aid).order_by(
        ArticleVersion.version_no.desc()
    ).limit(50).all()

    return render_template(
        'admin/article/form.html',
        column=col, article=article, fields=fields,
        status_choices=STATUS_CHOICES, versions=versions,
        default_status=article.status,
        trans_locales=[l for l in get_available_locales() if l != get_default_locale()],
        default_locale=get_default_locale(),
        default_editor_mode=Setting.get_editor_default_mode(),
    )


# ============================================================
# 工作流动作：提交审核 / 审核通过 / 审核驳回 / 发布 / 归档
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/submit-review', methods=['POST'])
@permission_required('content:submit_review', column_id_arg='cid')
def article_submit_review(cid: int, aid: int) -> Response:
    return _run_transition(cid, aid, ACTION_SUBMIT_REVIEW)


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/review-pass', methods=['POST'])
@permission_required('content:review', column_id_arg='cid')
def article_review_pass(cid: int, aid: int) -> Response:
    return _run_transition(cid, aid, ACTION_REVIEW_PASS)


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/review-reject', methods=['POST'])
@permission_required('content:review', column_id_arg='cid')
def article_review_reject(cid: int, aid: int) -> Response:
    return _run_transition(cid, aid, ACTION_REVIEW_REJECT)


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/publish', methods=['POST'])
@permission_required('content:publish', column_id_arg='cid')
def article_publish(cid: int, aid: int) -> Response:
    return _run_transition(cid, aid, ACTION_PUBLISH)


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/archive', methods=['POST'])
@permission_required('content:archive', column_id_arg='cid')
def article_archive(cid: int, aid: int) -> Response:
    return _run_transition(cid, aid, ACTION_ARCHIVE)


# ============================================================
# 版本列表 + 回滚
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/versions')
@permission_required('content:rollback', column_id_arg='cid')
def article_versions(cid: int, aid: int) -> str:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    if article.column_id != col.id or article.is_deleted:
        abort(404)
    page = max(safe_int(request.args.get('page'), 1), 1)
    versions = ArticleVersion.query.filter_by(article_id=aid).order_by(
        ArticleVersion.version_no.desc()
    ).paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/article/versions.html',
                           column=col, article=article, versions=versions)


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/versions/<int:vid>/rollback',
                methods=['POST'])
@permission_required('content:rollback', column_id_arg='cid')
def article_rollback(cid: int, aid: int, vid: int) -> Response:
    col = Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    v = db.get_or_404(ArticleVersion, vid)
    if article.column_id != col.id or article.is_deleted or v.article_id != article.id:
        abort(404)
    try:
        v.restore_to(article)
        article.updated_by = getattr(current_user, 'id', None)
        article.sync_enabled_from_status()
        # v3.1.5：版本快照只存 HTML，回滚后强制 html 格式并清空 Markdown 原文，
        # 避免 content_md 与回滚后的 content 不一致
        article.content_format = Editor.FORMAT_HTML
        article.content_md = None
        # 回滚后自动切换为草稿，避免误直接覆盖线上
        if article.status == STATUS_PUBLISHED:
            article.status = STATUS_DRAFT
            article.sync_enabled_from_status()
        db.session.commit()
        clear_content_cache(column_id=cid, article_id=aid)
        # 写入一个版本快照记录「回滚来源」
        ArticleVersion.snapshot(article, article.status,
                                note=f'回滚到版本 v{v.version_no}',
                                created_by=getattr(current_user, 'id', None))
        db.session.commit()
        flash(_gettext('已回滚到版本 v{0}，当前状态为草稿，请检查后重新提交（回滚后以富文本格式打开）').format(v.version_no), 'success')
        audit_log(OP_ROLLBACK, MODULE_ARTICLE, article.id, article.title,
                  {'to_version_no': v.version_no, 'title_snapshot': v.title})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('rollback failed')
        flash(_gettext('回滚失败，请查看日志'), 'danger')
    return redirect(url_for('admin.article_edit', cid=cid, aid=aid))


# ============================================================
# 删除 / 开关 / 批量（新：批量移动、批量发布、批量归档、批量删除）
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/delete', methods=['POST'])
@permission_required('content:delete', column_id_arg='cid')
def article_delete(cid: int, aid: int) -> Response:
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    article.is_deleted = True
    article.updated_by = getattr(current_user, 'id', None)
    db.session.commit()
    clear_content_cache(column_id=cid, article_id=aid)
    flash(_gettext('文章已删除'), 'success')
    audit_log(OP_DELETE, MODULE_ARTICLE, article.id, article.title, {'column_id': cid})
    return redirect(url_for('admin.article_index', cid=cid))


@admin_bp.route('/columns/<int:cid>/articles/<int:aid>/toggle', methods=['POST'])
@permission_required('content:publish', column_id_arg='cid')
def article_toggle(cid: int, aid: int) -> Response:
    article = Article.query.filter_by(id=aid, site_id=current_site_id()).first_or_404()
    article.is_enabled = not article.is_enabled
    # 同步回 status：启用即视为已发布
    if article.is_enabled:
        article.status = STATUS_PUBLISHED
    else:
        article.status = STATUS_DRAFT
    article.updated_by = getattr(current_user, 'id', None)
    db.session.commit()
    clear_content_cache(column_id=cid, article_id=aid)
    audit_log(OP_UPDATE, MODULE_ARTICLE, article.id, article.title,
              {'action': 'toggle', 'is_enabled': article.is_enabled})
    return redirect(url_for('admin.article_index', cid=cid))


@admin_bp.route('/columns/<int:cid>/articles/batch', methods=['POST'])
@permission_required('content:batch', column_id_arg='cid')
def article_batch(cid: int) -> Response:
    action = request.form.get('action')
    ids = [int(i) for i in request.form.getlist('ids[]') if i.isdigit()]
    if not ids:
        flash(_gettext('未选择文章'), 'warning')
        return redirect(url_for('admin.article_index', cid=cid))

    articles = Article.query.filter(Article.id.in_(ids), Article.column_id == cid).all()
    count = len(articles)

    # 栏目权限：确保操作者拥有该 cid 栏目权限（permission_required 已做）
    uid = getattr(current_user, 'id', None)
    # 发布类批量动作受栏目级「可发布」标志约束
    if action in ('publish', 'enable') and not current_user.column_flag('can_publish', cid):
        flash(_gettext('您在该栏目没有「发布」权限'), 'warning')
        return redirect(url_for('admin.article_index', cid=cid))

    if action == 'enable':
        for a in articles:
            a.is_enabled = True
            a.status = STATUS_PUBLISHED
            a.sync_enabled_from_status()
        msg = f'已发布 {count} 篇文章'
        audit_op = OP_PUBLISH
    elif action == 'disable':
        for a in articles:
            a.is_enabled = False
            a.status = STATUS_DRAFT
            a.sync_enabled_from_status()
        msg = f'已撤回 {count} 篇文章'
        audit_op = OP_UPDATE
    elif action == 'delete':
        for a in articles:
            a.is_deleted = True
            a.updated_by = uid
        msg = f'已删除 {count} 篇文章'
        audit_op = OP_DELETE
    elif action == 'publish':
        for a in articles:
            a.status = STATUS_PUBLISHED
            a.reject_reason = None
            a.sync_enabled_from_status()
            a.updated_by = uid
        msg = f'已批量发布 {count} 篇文章'
        audit_op = OP_PUBLISH
    elif action == 'archive':
        for a in articles:
            a.status = STATUS_ARCHIVED
            a.sync_enabled_from_status()
            a.updated_by = uid
        msg = f'已批量归档 {count} 篇文章'
        audit_op = OP_ARCHIVE
    elif action == 'submit_review':
        for a in articles:
            if can_transition(a.status, ACTION_SUBMIT_REVIEW):
                a.status = STATUS_REVIEW
                a.reject_reason = None
                a.sync_enabled_from_status()
                a.updated_by = uid
        msg = f'已批量提交审核（仅草稿/归档状态有效）：{count} 篇'
        audit_op = OP_UPDATE
    elif action == 'move':
        target_cid: Any = request.form.get('target_column_id')
        try:
            target_cid = int(target_cid)
        except (TypeError, ValueError):
            flash(_gettext('目标栏目无效'), 'danger')
            return redirect(url_for('admin.article_index', cid=cid))
        # 目标栏目必须是 list 类型且操作者有权限
        target_col = Column.query.filter_by(id=target_cid, is_deleted=False, site_id=current_site_id()).first()
        if target_col is None or target_col.type != 'list':
            flash(_gettext('目标栏目不存在或不是列表栏目'), 'danger')
            return redirect(url_for('admin.article_index', cid=cid))
        # RBAC 目标栏目权限检查
        if not (getattr(current_user, 'is_super', False) or
                current_user.can_access_column(target_cid)):
            flash(_gettext('您对目标栏目没有操作权限'), 'danger')
            return redirect(url_for('admin.article_index', cid=cid))
        for a in articles:
            a.column_id = target_cid
            a.updated_by = uid
        msg = f'已移动 {count} 篇到栏目「{target_col.name}」'
        audit_op = OP_BATCH
    else:
        flash(_gettext('未知动作 {0}').format(action), 'warning')
        return redirect(url_for('admin.article_index', cid=cid))

    db.session.commit()
    clear_content_cache(column_id=cid)
    # 批量操作逐篇更新搜索索引（clear_content_cache 仅在传 article_id 时
    # 才触发单篇索引，批量路径此前漏更新，导致 Whoosh 等索引与库不一致）
    for a in articles:
        try:
            reindex_article(a.id)
        except Exception:
            current_app.logger.exception('批量操作更新文章 %s 索引失败', a.id)
    flash(msg, 'success')
    audit_log(audit_op if audit_op else OP_BATCH, MODULE_ARTICLE,
              None, None,
              {'action': action, 'count': count, 'ids': ids, 'from_column_id': cid,
               'target_column_id': (request.form.get('target_column_id')
                                    if action == 'move' else None)})
    return redirect(url_for('admin.article_index', cid=cid))


# ============================================================
# 其它：获取所有列表栏目（用于批量移动的目标选择下拉）
# ============================================================

@admin_bp.route('/api/list-columns')
@permission_required('column:manage')
def api_list_columns() -> Response:
    """给批量移动、用户权限分配等场景返回可选列表栏目（含层级）。"""
    cols = Column.query.filter_by(type='list', is_deleted=False, site_id=current_site_id()).all()
    # 过滤当前用户可见的栏目
    u = current_user
    if not getattr(u, 'is_super', False):
        allowed = u.get_allowed_column_ids()
        if allowed is not None:
            cols = [c for c in cols if c.id in allowed]
    tree = _build_tree_with_depth(cols)
    return jsonify({'columns': [
        {'id': c.id, 'name': ('— ' * c._depth) + c.name} for c in tree
    ]})


# ============================================================
# Word 导入（保留，加权限）
# ============================================================

@admin_bp.route('/columns/<int:cid>/articles/import-word', methods=['POST'])
@permission_required('content:create', column_id_arg='cid')
def article_import_word(cid: int) -> Any:
    Column.query.filter_by(id=cid, site_id=current_site_id()).first_or_404()
    file_storage = request.files.get('docx')
    if not file_storage or not file_storage.filename:
        return jsonify({'error': '未选择文件'}), 400
    name = file_storage.filename
    if '.' not in name or name.rsplit('.', 1)[1].lower() != 'docx':
        return jsonify({'error': '仅支持 .docx 格式'}), 400
    try:
        html, messages = convert_docx_to_html(file_storage)
    except Exception as e:
        current_app.logger.exception('Word 导入失败')
        return jsonify({'error': f'解析文档失败：{e}'}), 500
    return jsonify({'html': html, 'messages': messages})
