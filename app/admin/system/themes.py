"""v2.2.0 主题管理：列表 + 上传压缩包 + 启用（即时生效，无需重启）。

与插件上传共用 8 步校验框架，校验项略有差异：
  - 必备文件：manifest.json 必需 + THEME_REQUIRED_FILES 中 7 个基础模板（index/list/article/page/base/404/500）
  - 若主题目录已存在但为内置主题（manifest.builtin=true），禁止覆盖；自定义主题覆盖同样要求先删除
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tarfile
import tempfile
from typing import Any
import zipfile

from flask import (render_template, redirect, url_for, request, flash,
                   send_file, current_app)

from flask_babel import gettext as _gettext
from werkzeug.wrappers import Response
from ...extensions import db, cache
from ...models.audit import (OP_UPDATE, OP_UPLOAD, OP_DELETE, OP_EXPORT,
                            MODULE_SETTING)
from ...models.setting import Setting
from ...utils.helpers import permission_required, audit_log
from ...utils.pack import zip_directory
from ...utils.themes import (
    THEMES_DIR,
    THEME_ALLOWED_EXTS,
    THEME_REQUIRED_FILES,
    THEME_SLUG_RE,
    get_active_theme,
    list_theme_records,
)
from .. import admin_bp
from ..confirm import verify_delete_captcha

# ------- 校验工具（与 plugins.py 同构，校验规则不同） -------

def _safe_join(base: str, member_path: str) -> str:
    if os.path.isabs(member_path):
        raise ValueError(_gettext('文件包含绝对路径：{0}').format(member_path))
    normalized = member_path.replace('\\', '/').lstrip('/')
    target = os.path.normpath(os.path.join(base, normalized))
    base_abs = os.path.normpath(os.path.abspath(base))
    target_abs = os.path.normpath(os.path.abspath(target))
    if not (target_abs == base_abs
            or target_abs.startswith(base_abs + os.sep)):
        raise ValueError(_gettext('文件包含路径穿越：{0}').format(member_path))
    return target


def _is_path_traversal(name: str) -> bool:
    if not name:
        return False
    n = name.replace('\\', '/').strip()
    if n.startswith('/') or os.path.isabs(n):
        return True
    parts = [p for p in n.split('/') if p not in ('', '.')]
    depth = 0
    for p in parts:
        if p == '..':
            depth -= 1
            if depth < 0:
                return True
        else:
            depth += 1
    return False


def _extract_archive(stream: Any, ext: str, unpacked: str) -> str | None:
    try:
        if ext == 'zip':
            data = stream.read()
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                bad = [m.filename for m in zf.infolist()
                       if _is_path_traversal(m.filename)]
                if bad:
                    return '压缩包含非法路径项：' + '、'.join(bad[:5])
                for info in zf.infolist():
                    dst = _safe_join(unpacked, info.filename)
                    if info.is_dir():
                        os.makedirs(dst, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with zf.open(info) as src, open(dst, 'wb') as out:
                        shutil.copyfileobj(src, out)
            return None
        else:
            data = stream.read()
            with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tf:
                bad = [m.name for m in tf.getmembers()
                       if _is_path_traversal(m.name)]
                if bad:
                    return '压缩包含非法路径项：' + '、'.join(bad[:5])
                for member in tf.getmembers():
                    dst = _safe_join(unpacked, member.name)
                    if member.isdir():
                        os.makedirs(dst, exist_ok=True)
                        continue
                    if not member.isfile():
                        continue
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    extracted = tf.extractfile(member)
                    if extracted is None:
                        continue
                    with open(dst, 'wb') as out:
                        shutil.copyfileobj(extracted, out)
            return None
    except (zipfile.BadZipFile, tarfile.TarError) as e:
        return f'压缩包损坏或格式错误：{e}'
    except ValueError as e:
        return str(e)
    except OSError as e:
        return f'写临时目录失败：{e}'


BUILDER_FIXTURE_FILES = frozenset(('home.json', 'page.json', 'list.json',
                                   'article.json'))


def _validate_builder_fixtures(root: str) -> None:
    """校验主题包内可选的 builder/<scope>.json。

    - 无 builder/ 目录：直接通过（构建器回退核心默认布局）；
    - builder/ 顶层只允许 home/page/list/article 四个 JSON，其余拒绝
      （组件覆写模板是 builder/widgets/*.html，不接受其他 JSON）；
    - 每个 JSON 必须可解析且通过与后台同一套 validate_layout 校验
      （组件类型必须已注册——依赖可选插件组件的主题需先安装插件）。
    """
    builder_dir = os.path.join(root, 'builder')
    if not os.path.isdir(builder_dir):
        return
    # 延迟导入：避免 admin ↔ builder 模块在导入期相互引用
    from ...builder.schema import validate_layout, LayoutError

    for name in sorted(os.listdir(builder_dir)):
        fp = os.path.join(builder_dir, name)
        if not os.path.isfile(fp) or not name.endswith('.json'):
            continue
        if name not in BUILDER_FIXTURE_FILES:
            raise ValueError(_gettext(
                'builder/{0} 不被识别：构建器默认布局仅允许 '
                'home.json / page.json / list.json / article.json'
            ).format(name))
        try:
            with open(fp, 'r', encoding='utf-8') as f:
                layout = json.load(f)
        except (ValueError, OSError) as e:
            raise ValueError(_gettext(
                'builder/{0} 不是合法 JSON：{1}').format(name, e))
        try:
            validate_layout(layout)
        except LayoutError as e:
            raise ValueError(_gettext(
                'builder/{0} 构建器默认布局校验失败：{1}').format(name, e))


def _find_root(unpacked: str) -> str | None:
    if os.path.isfile(os.path.join(unpacked, 'manifest.json')):
        return unpacked
    entries = [e for e in os.listdir(unpacked)
               if os.path.isdir(os.path.join(unpacked, e))
               and e not in ('__MACOSX',)]
    if len(entries) == 1:
        sub = os.path.join(unpacked, entries[0])
        if os.path.isfile(os.path.join(sub, 'manifest.json')):
            return sub
    return None


def _validate_theme_package(
    unpacked: str, themes_dir: str
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    """返回 (root, slug, manifest, meta)。不合法抛 ValueError(str)。"""
    root = _find_root(unpacked)
    if root is None:
        raise ValueError(_gettext('未找到 manifest.json，主题包结构不符合规范'))

    # 1) manifest
    mf = os.path.join(root, 'manifest.json')
    try:
        with open(mf, 'r', encoding='utf-8') as f:
            manifest = json.load(f)
    except (ValueError, OSError) as e:
        raise ValueError(_gettext('manifest.json 解析失败：{0}').format(e))
    if not isinstance(manifest, dict):
        raise ValueError(_gettext('manifest.json 必须是 JSON 对象'))

    slug = (manifest.get('slug') or '').strip()
    if not slug:
        raise ValueError(_gettext('manifest.json 缺少必填字段 slug'))
    if not THEME_SLUG_RE.match(slug):
        raise ValueError(
            _gettext('manifest.json 的 slug 格式不合法，只能包含字母/数字/连字符/下划线，长度 2-32 位（当前：{0}）').format(slug))

    # 2) 必备模板：THEME_REQUIRED_FILES ∪ manifest.template_required
    extra = manifest.get('template_required') or []
    if isinstance(extra, str):
        extra = [x.strip() for x in extra.split(',') if x.strip()]
    required = list(THEME_REQUIRED_FILES)
    for x in extra:
        if isinstance(x, str) and x and x not in required:
            required.append(x)
    missing = [f for f in required if not os.path.isfile(os.path.join(root, f))]
    if missing:
        raise ValueError(_gettext('缺少必备模板文件：') + '、'.join(missing)
                         + _gettext('（主题需包含 index/list/article/page/base/404/500 等基础模板）'))

    # 2.1) 可选的页面构建器默认布局 builder/<scope>.json：随包即校验。
    # 第三方主题不带该目录时，构建器自动回退核心默认布局（default 等价）；
    # 一旦携带就必须合法，避免启用后用户点「默认布局」才得到空白页。
    _validate_builder_fixtures(root)

    # 3) 形态 B（平铺）→ 包一层
    if root == unpacked:
        new_root = os.path.join(unpacked, '__target_' + slug)
        os.makedirs(new_root, exist_ok=True)
        for item in os.listdir(root):
            if item.startswith('__target_'):
                continue
            shutil.move(os.path.join(root, item),
                        os.path.join(new_root, item))
        root = new_root

    # 4) 目录冲突禁止覆盖；内置主题一律禁止覆盖
    target = os.path.join(themes_dir, slug)
    if os.path.isdir(target):
        existing_mf: dict[str, Any]
        try:
            with open(os.path.join(target, 'manifest.json'), 'r',
                      encoding='utf-8') as f:
                existing_mf = json.load(f)
        except (ValueError, OSError):
            existing_mf = {}
        builtin = bool(existing_mf.get('builtin')) if isinstance(existing_mf, dict) else False
        if builtin:
            raise ValueError(
                _gettext('目标目录 themes/{0}/ 为<b>官方内置主题</b>，禁止覆盖；如想自定义请以其它 slug 命名后上传。').format(slug))
        raise ValueError(
            _gettext('主题目录已存在：themes/{0}/，请先备份并删除该目录后再上传，避免误覆盖正在使用的自定义主题。').format(slug))

    # 5) 汇总元数据
    file_count = 0
    total_bytes = 0
    tpl_count = 0
    for dp, _dn, fn in os.walk(root):
        for name in fn:
            fp = os.path.join(dp, name)
            try:
                total_bytes += os.path.getsize(fp)
            except OSError:
                pass
            file_count += 1
            if name.endswith('.html'):
                tpl_count += 1
    meta: dict[str, Any] = {
        'file_count': file_count,
        'size_kb': round(total_bytes / 1024, 1),
        'template_count': tpl_count,
        'required_files': required,
    }
    return root, slug, manifest, meta


# ------- 视图 -------

@admin_bp.route('/themes')
@permission_required('system:settings')
def theme_index() -> str:
    records = list_theme_records()
    active = get_active_theme()
    # 缺模板的主题仍可列出但会标红，启用按钮变灰
    return render_template(
        'admin/theme/index.html',
        themes=records,
        active=active,
        allowed_exts=' / '.join(THEME_ALLOWED_EXTS),
        required_files='、'.join(THEME_REQUIRED_FILES + ('manifest.json',)),
    )


@admin_bp.route('/themes/<slug>/activate', methods=['POST'])
@permission_required('system:settings')
def theme_activate(slug: str) -> Response:
    """启用主题（Setting.site_theme = slug）→ 即时生效。

    启用前校验：目录必须存在且必备模板齐全；否则拒绝。
    """
    # slug 来自 URL，严格校验（与删除/下载路由一致），防路径穿越
    if not THEME_SLUG_RE.match(slug or ''):
        flash(_gettext('非法的主题标识'), 'danger')
        return redirect(url_for('admin.theme_index'))

    target_dir = os.path.join(THEMES_DIR, slug)
    if not os.path.isdir(target_dir):
        flash(_gettext('主题目录不存在：themes/{0}/').format(slug), 'danger')
        return redirect(url_for('admin.theme_index'))

    # 读取 manifest（若有）+ 检查必备模板
    mf_path = os.path.join(target_dir, 'manifest.json')
    mf: dict[str, Any] = {}
    if os.path.isfile(mf_path):
        try:
            with open(mf_path, 'r', encoding='utf-8') as f:
                mf = json.load(f)
        except (ValueError, OSError):
            mf = {}
    if not isinstance(mf, dict):
        mf = {}
    extra = mf.get('template_required') or []
    if isinstance(extra, str):
        extra = [x.strip() for x in extra.split(',') if x.strip()]
    required = list(THEME_REQUIRED_FILES)
    for x in extra:
        if isinstance(x, str) and x and x not in required:
            required.append(x)
    missing = [f for f in required
               if not os.path.isfile(os.path.join(target_dir, f))]
    if missing:
        flash(_gettext('主题 {0} 缺少必备模板：{1}，无法启用').format(slug, "、".join(missing)),
              'danger')
        return redirect(url_for('admin.theme_index'))

    # 构建器默认布局复检：拦截上传校验上线前遗留的脏主题目录
    try:
        _validate_builder_fixtures(target_dir)
    except ValueError as e:
        flash(_gettext('主题 {0} 无法启用：{1}').format(slug, e), 'danger')
        return redirect(url_for('admin.theme_index'))

    old_theme = Setting.get('site_theme') or 'default'
    if old_theme == slug:
        flash(_gettext('「{0}」已是当前启用主题').format(mf.get("name") or slug), 'info')
        return redirect(url_for('admin.theme_index'))

    Setting.set('site_theme', slug)
    db.session.commit()

    # v2.6.3 修复：切换主题后必须清空前台整页缓存。
    # 前台页面缓存键不含主题标识（见 frontend/views.py _try_cache），
    # 否则旧主题渲染的 HTML 会在 TTL 内继续命中，导致各页面主题不一致。
    # 这里无条件清空（不经过 clear_content_cache 的 cache_enable 早退判断），
    # 覆盖「先开缓存产生页面、再关缓存切主题」的边缘场景。
    try:
        from ...utils.helpers import purge_cache_prefix
        purge_cache_prefix()
    except Exception as e:
        # 清缓存失败不阻断主题切换，旧缓存将在 TTL 到期后自然失效
        current_app.logger.warning('主题切换后清空前台缓存失败：%s', e)

    name = (mf.get('name') or '').strip() or slug
    audit_log(OP_UPDATE, MODULE_SETTING, target_id='site_theme',
              target_name=name,
              detail={'site_theme': [old_theme, slug],
                      'version': (mf.get('version') or '').strip(),
                      'author': (mf.get('author') or '').strip(),
                      })
    flash(_gettext('主题「{0}」启用成功，前台立即生效').format(name), 'success')
    return redirect(url_for('admin.theme_index'))


@admin_bp.route('/themes/<slug>/delete', methods=['POST'])
@permission_required('system:settings')
def theme_delete(slug: str) -> Response:
    """删除主题：验证码确认后物理删除 themes/<slug>/ 目录。

    防护：slug 格式校验（防路径穿越）→ 内置主题禁止 → 当前启用中禁止（先切换）。
    删除后 get_active_theme() 若引用该主题会自动兜底回退 default，前台不空白。
    """
    err = verify_delete_captcha()
    if err:
        flash(err, 'danger')
        return redirect(url_for('admin.theme_index'))

    # slug 来自 URL，严格校验防路径穿越
    if not THEME_SLUG_RE.match(slug or ''):
        flash(_gettext('非法的主题标识'), 'danger')
        return redirect(url_for('admin.theme_index'))

    target_dir = os.path.join(THEMES_DIR, slug)
    if not os.path.isdir(target_dir):
        flash(_gettext('主题目录不存在：themes/{0}/').format(slug), 'danger')
        return redirect(url_for('admin.theme_index'))

    # manifest（可能缺失，缺失时按非内置处理）
    mf_path = os.path.join(target_dir, 'manifest.json')
    mf: dict[str, Any] = {}
    if os.path.isfile(mf_path):
        try:
            with open(mf_path, 'r', encoding='utf-8') as f:
                mf = json.load(f)
        except (ValueError, OSError):
            mf = {}
    if not isinstance(mf, dict):
        mf = {}

    if mf.get('builtin'):
        name = (mf.get('name') or '').strip() or slug
        flash(_gettext('「{0}」为官方内置主题，不支持删除（删除会导致系统模板缺失）').format(name),
              'danger')
        return redirect(url_for('admin.theme_index'))

    # 当前启用中的主题禁止删除（含目录名与 manifest.slug 双重判断）
    active = get_active_theme()
    if active == slug or (mf.get('slug') or '').strip() == active:
        flash(_gettext('该主题正在启用中，请先切换到其他主题再删除'), 'danger')
        return redirect(url_for('admin.theme_index'))

    name = (mf.get('name') or '').strip() or slug
    version = (mf.get('version') or '').strip()

    try:
        shutil.rmtree(target_dir)
    except OSError as e:
        flash(_gettext('删除主题目录失败：{0}（请检查目录写权限）').format(e), 'danger')
        return redirect(url_for('admin.theme_index'))

    audit_log(OP_DELETE, MODULE_SETTING, target_id=slug, target_name=name,
              detail={'action': '删除主题', 'version': version})
    flash(_gettext('主题「{0}」已删除，目录 themes/{1}/ 已移除').format(name, slug), 'success')
    return redirect(url_for('admin.theme_index'))


@admin_bp.route('/themes/<slug>/download')
@permission_required('system:settings')
def theme_download(slug: str) -> Response:
    """打包下载主题目录为 zip（单目录形态，可在其他站点直接上传复用）。"""
    if not THEME_SLUG_RE.match(slug or ''):
        flash(_gettext('非法的主题标识'), 'danger')
        return redirect(url_for('admin.theme_index'))

    target_dir = os.path.join(THEMES_DIR, slug)
    if not os.path.isdir(target_dir):
        flash(_gettext('主题目录不存在：themes/{0}/').format(slug), 'danger')
        return redirect(url_for('admin.theme_index'))

    # manifest 可能有缺失（缺失时按目录名处理）
    mf_path = os.path.join(target_dir, 'manifest.json')
    mf: dict[str, Any] = {}
    if os.path.isfile(mf_path):
        try:
            with open(mf_path, 'r', encoding='utf-8') as f:
                mf = json.load(f)
        except (ValueError, OSError):
            mf = {}
    if not isinstance(mf, dict):
        mf = {}

    name = (mf.get('name') or '').strip() or slug
    version = (mf.get('version') or '').strip()

    buf, file_count = zip_directory(target_dir, slug)
    audit_log(OP_EXPORT, MODULE_SETTING, target_id=slug, target_name=name,
              detail={'action': '下载主题包', 'version': version,
                      'file_count': file_count,
                      'size_kb': round(buf.getbuffer().nbytes / 1024, 1)})
    return send_file(buf, mimetype='application/zip', as_attachment=True,
                     download_name=f'{slug}.zip')


@admin_bp.route('/themes/upload', methods=['POST'])
@permission_required('system:settings')
def theme_upload() -> Response:
    f = request.files.get('archive')
    if f is None or not f.filename:
        flash(_gettext('请选择主题压缩包'), 'danger')
        return redirect(url_for('admin.theme_index'))

    raw_name = f.filename or ''
    lower = raw_name.lower()
    if lower.endswith('.tar.gz'):
        ext = 'tar.gz'
    else:
        ext = lower.rsplit('.', 1)[-1] if '.' in lower else ''
    if ext not in THEME_ALLOWED_EXTS:
        flash(_gettext('非法文件类型：仅允许 {0}').format(" / ".join(THEME_ALLOWED_EXTS)),
              'danger')
        return redirect(url_for('admin.theme_index'))

    os.makedirs(THEMES_DIR, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix='zhycms_theme_')
    try:
        unpacked = os.path.join(workdir, 'unpacked')
        os.makedirs(unpacked, exist_ok=True)
        err = _extract_archive(f.stream, ext, unpacked)
        if err:
            flash(_gettext('解压失败：{0}').format(err), 'danger')
            return redirect(url_for('admin.theme_index'))
        try:
            root, slug, manifest, meta = _validate_theme_package(
                unpacked, THEMES_DIR)
        except ValueError as e:
            flash(_gettext('主题包不合法：{0}').format(e), 'danger')
            return redirect(url_for('admin.theme_index'))
        # v3.1.8（VULN-001）：模板静态安全审计，拦截含 SSTI 危险标识符的模板
        from ...utils.template_safety import audit_theme_templates
        audit_ok, violations = audit_theme_templates(root)
        if not audit_ok:
            detail = '；'.join('{0}: {1}'.format(rel, reason)
                               for rel, reason in violations[:5])
            flash(_gettext('主题包安全审计未通过：{0}').format(detail), 'danger')
            audit_log(OP_UPLOAD, MODULE_SETTING, target_id='-',
                      target_name=slug,
                      detail={'action': '上传主题被拒',
                              'reason': 'template_audit',
                              'violations': [list(v) for v in violations[:20]]})
            return redirect(url_for('admin.theme_index'))
        target = os.path.join(THEMES_DIR, slug)
        try:
            shutil.move(root, target)
        except OSError as e:
            flash(_gettext('写入 themes 目录失败：{0}').format(e), 'danger')
            return redirect(url_for('admin.theme_index'))

        name = (manifest.get('name') or '').strip() or slug
        ver = (manifest.get('version') or '').strip()
        flash(_gettext('主题「{0}」（{1} v{2}）上传成功，可在下方列表中点击「启用」应用到前台；未生效可刷新页面或重启。').format(name, slug, ver or "-"),
              'success')
        audit_log(OP_UPLOAD, MODULE_SETTING,
                  target_id=slug, target_name=name,
                  detail={'action': '上传主题',
                          'version': ver,
                          'author': (manifest.get('author') or '').strip(),
                          'file_count': meta['file_count'],
                          'size_kb': meta['size_kb'],
                          'template_count': meta['template_count'],
                          })
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for('admin.theme_index'))
