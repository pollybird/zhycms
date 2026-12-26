"""主题与模板辅助工具：管理多主题、列出可用模板、主题包上传校验。"""
from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache
from typing import Any

from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from ..models.setting import Setting

logger = logging.getLogger(__name__)

# 模板根目录（app/frontend/templates/themes）
THEMES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'frontend', 'templates', 'themes'
)

# 主题上传：扩展名白名单（v2.6.0 起统一定义在 app/constants.py）
from ..constants import Upload as _U

THEME_ALLOWED_EXTS = _U.THEME_EXTS
THEME_SLUG_RE = re.compile(r'^[a-zA-Z0-9_-]{2,32}$')

# 主题必备模板文件（缺一不可，否则主题不完整会在渲染时抛错）
# index: 首页 / list: 列表栏目文章列表 / article: 详情 / page: 单页 / base: 基础骨架
# 404/500/closed: 系统错误与维护页
THEME_REQUIRED_FILES = (
    'index.html', 'list.html', 'article.html', 'page.html',
    'base.html', '404.html', '500.html',
)

# manifest.json 中可选声明 template_required（自定义主题可加 form.html）；
# 校验时会把 THEME_REQUIRED_FILES ∪ manifest.template_required(若有) 合并为最终要求。

# 受保护的基础模板（不允许栏目指定）
SYSTEM_TEMPLATES = {'base', '404', '500', 'closed', 'form_closed'}


def _read_manifest(theme_dir: str) -> dict[str, Any]:
    """读取主题目录的 manifest.json；失败返回 {}。"""
    mf = os.path.join(theme_dir, 'manifest.json')
    if not os.path.isfile(mf):
        return {}
    try:
        with open(mf, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (ValueError, OSError):
        return {}


def list_theme_records(active: str | None = None) -> list[dict[str, Any]]:
    """返回所有已发现主题的记录列表。

    每条记录: {
        slug, name, version, description, author, builtin,
        is_active: bool,
        required_files: [template_required 合并结果],
        present_required_files: [真正存在的必备模板],
        missing_required_files: [缺失的必备模板],
        template_count: .html 文件数,
        has_list_product: bool,
    }
    """
    if active is None:
        active = get_active_theme()
    records: list[dict[str, Any]] = []
    if not os.path.isdir(THEMES_DIR):
        return records
    for slug in sorted(os.listdir(THEMES_DIR)):
        d = os.path.join(THEMES_DIR, slug)
        if not os.path.isdir(d):
            continue
        mf = _read_manifest(d)
        if not isinstance(mf, dict):
            mf = {}
        # slug 以 manifest.slug 优先，否则目录名
        mf_slug = (mf.get('slug') or '').strip() or slug
        # 必备模板：基础强制 + manifest 声明的额外项
        extra = mf.get('template_required') or []
        if isinstance(extra, str):
            extra = [x.strip() for x in extra.split(',') if x.strip()]
        required = list(THEME_REQUIRED_FILES)
        for x in extra:
            if isinstance(x, str) and x and x not in required:
                required.append(x)
        present = [f for f in required if os.path.isfile(os.path.join(d, f))]
        missing = [f for f in required if f not in present]
        tpl_count = sum(1 for f in os.listdir(d) if f.endswith('.html'))
        builder_dir = os.path.join(d, 'builder')
        builder_fixtures = sorted(
            f[:-5] for f in os.listdir(builder_dir)
            if f.endswith('.json') and f[:-5] in
            ('home', 'page', 'list', 'article')
        ) if os.path.isdir(builder_dir) else []
        records.append({
            'slug': mf_slug,
            'dir_name': slug,  # 目录名（与 slug 不一致时的真实路径来源）
            'name': (mf.get('name') or '').strip() or mf_slug,
            'version': (mf.get('version') or '').strip() or '-',
            'description': (mf.get('description') or '').strip(),
            'author': (mf.get('author') or '').strip(),
            'builtin': bool(mf.get('builtin')),
            'is_active': (mf_slug == active) or (slug == active),
            'required_files': required,
            'present_required_files': present,
            'missing_required_files': missing,
            'template_count': tpl_count,
            'has_list_product': os.path.isfile(os.path.join(d, 'list_product.html')),
            # v3.0.0：主题自带的页面构建器默认布局作用域（空=回退系统核心）
            'builder_fixtures': builder_fixtures,
        })
    return records

# 各栏目类型可选择的模板分类
# list: 用于列表栏目自身的列表页
# detail: 用于列表栏目下文章详情页
# page: 用于单页栏目自身的页面
TEMPLATE_CATEGORIES = {
    'list': {
        'label': '列表页模板',
        'default': 'list',
        'help': '该列表栏目展示文章列表时使用的模板',
    },
    'detail': {
        'label': '内容页模板',
        'default': 'article',
        'help': '该列表栏目下文章详情页使用的模板',
    },
    'page': {
        'label': '单页模板',
        'default': 'page',
        'help': '该单页栏目展示时使用的模板',
    },
}


def get_active_theme() -> str:
    """获取当前启用的主题名称（v3.2.0：站点主题 → 全局主题 fallback）。"""
    theme = ''
    try:
        from ..sites import current_site
        site = current_site()
        if site is not None and site.theme:
            theme = site.theme.strip()
    except (ImportError, RuntimeError, SQLAlchemyError) as e:
        # 站群不可用（迁移/初始化/无请求上下文）时回退全局主题
        logger.warning('读取站点主题失败，回退全局主题：%s', e)
        theme = ''
    if not theme:
        theme = (Setting.get('site_theme') or 'default').strip()
    # 校验主题目录存在
    if not os.path.isdir(os.path.join(THEMES_DIR, theme)):
        return 'default'
    return theme


# ===== v3.4.0：前端双栈（legacy=BS4/jQuery3，modern=BS5/jQuery4）=====
UI_STACK_LEGACY = 'legacy'
UI_STACK_MODERN = 'modern'
# 站点级设置键：auto（跟随主题声明）| legacy | modern
UI_STACK_SETTING_KEY = 'frontend_ui_stack'
UI_STACK_SETTING_CHOICES = ('auto', UI_STACK_LEGACY, UI_STACK_MODERN)
# 主题 manifest.assets.ui 取值 → 运行时栈
MANIFEST_UI_TO_STACK = {'bs5': UI_STACK_MODERN, 'bs4': UI_STACK_LEGACY}


def get_theme_ui_declaration(theme: str | None = None) -> str | None:
    """返回主题 manifest.assets.ui 声明值（bs4 / bs5）。

    未声明、manifest 缺失或字段类型异常时返回 None，由调用方按
    fail-safe 语义回退 legacy（用户自制主题一律旧栈）。
    """
    if theme is None:
        theme = get_active_theme()
    mf = _read_manifest(os.path.join(THEMES_DIR, theme))
    assets = mf.get('assets')
    if not isinstance(assets, dict):
        return None
    ui = assets.get('ui')
    if not isinstance(ui, str):
        return None
    return ui.strip().lower() or None


def resolve_ui_stack(theme: str | None = None) -> str:
    """解析前台运行时栈：站点设置 → 主题 manifest → fail-safe legacy。

    优先级（v3.4.0 §3.2）：
      1. ``frontend_ui_stack`` 显式 legacy → legacy；
      2. ``frontend_ui_stack`` 显式 modern → 仍需主题声明 bs5，否则回退 legacy；
      3. ``auto``（默认）→ 按 manifest.assets.ui；无声明 → legacy。
    """
    setting = 'auto'
    try:
        setting = (Setting.get(UI_STACK_SETTING_KEY) or 'auto').strip().lower()
    except (RuntimeError, SQLAlchemyError) as e:
        # 安装向导/迁移未完成时无 settings 表，按默认 auto 处理
        logger.warning('读取前端栈设置失败，按 auto 处理：%s', e)
    if setting not in UI_STACK_SETTING_CHOICES:
        setting = 'auto'
    declared = MANIFEST_UI_TO_STACK.get(get_theme_ui_declaration(theme) or '',
                                        UI_STACK_LEGACY)
    if setting == UI_STACK_LEGACY:
        return UI_STACK_LEGACY
    if setting == UI_STACK_MODERN:
        return UI_STACK_MODERN if declared == UI_STACK_MODERN else UI_STACK_LEGACY
    return declared


def theme_template(template_name: str) -> str:
    """将模板名转换为带主题前缀的完整路径，如 'list' -> 'themes/default/list.html'。"""
    theme = get_active_theme()
    return f'themes/{theme}/{template_name}.html'


def list_themes() -> list[tuple[str, str]]:
    """列出所有可用主题。
    返回 [(name, name), ...]，name 即目录名。
    """
    themes: list[tuple[str, str]] = []
    if not os.path.isdir(THEMES_DIR):
        return [('default', 'default')]
    for name in sorted(os.listdir(THEMES_DIR)):
        if os.path.isdir(os.path.join(THEMES_DIR, name)):
            themes.append((name, name))
    return themes if themes else [('default', 'default')]


def list_theme_templates(theme: str | None = None,
                         category: str | None = None) -> list[tuple[str, str]]:
    """列出指定主题下可选的模板。
    category: 'list' / 'detail' / 'page' / None(全部)
    返回 [(name, label), ...]
    """
    if theme is None:
        theme = get_active_theme()
    theme_dir = os.path.join(THEMES_DIR, theme)
    if not os.path.isdir(theme_dir):
        return []

    # 根据分类确定匹配模式
    if category == 'list':
        # 列表页模板：list 开头
        prefix = 'list'
    elif category == 'detail':
        # 内容页模板：article 开头
        prefix = 'article'
    elif category == 'page':
        # 单页模板：page 开头
        prefix = 'page'
    else:
        prefix = None

    templates: list[tuple[str, str]] = []
    for fname in sorted(os.listdir(theme_dir)):
        if not fname.endswith('.html'):
            continue
        name = fname[:-5]  # 去掉 .html
        if name in SYSTEM_TEMPLATES:
            continue
        if name in ('index', 'search', 'column_children', 'form'):
            continue
        if prefix and not name.startswith(prefix):
            continue
        templates.append((name, name))

    return templates


def get_column_template(column: Any, category: str) -> str:
    """获取栏目的指定模板，未设置则返回默认值。
    category: 'list' / 'detail' / 'page'
    """
    default = TEMPLATE_CATEGORIES[category]['default']
    if column is None:
        return default

    field_map = {
        'list': 'list_template',
        'detail': 'detail_template',
        'page': 'page_template',
    }
    value = getattr(column, field_map[category], None)
    if not value or not value.strip():
        return default

    # 校验模板文件存在
    theme = get_active_theme()
    template_path = os.path.join(THEMES_DIR, theme, f'{value.strip()}.html')
    if not os.path.isfile(template_path):
        return default

    return value.strip()
