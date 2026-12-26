"""插件前端模板双栈测试（v3.4.0 M5）。

- 后台插件模板固定 modern：不得残留 Bootstrap 4 专属类名/属性；
- 前台插件模板跟随主题栈：必须通过 ``_ui/stack.html`` 宏输出标记，
  模板内不得直接写 BS4 专属写法；
- 宏在 modern / legacy 下输出正确（BS5 / BS4）；
- 11 个插件版本与 manifest 同步升到 2.0.0。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = ROOT / 'plugins'

ADMIN_TEMPLATES = [
    'admin_sms_2fa/templates/admin/sms_2fa/settings.html',
    'admin_sms_2fa/templates/admin/sms_2fa/verify.html',
    'analytics/templates/analytics/settings.html',
    'auto_translate/templates/auto_translate/settings.html',
    'banner/templates/banner/group_form.html',
    'banner/templates/banner/group_index.html',
    'banner/templates/banner/item_form.html',
    'banner/templates/banner/items.html',
    'db_migrator/templates/db_migrator/index.html',
    'form/templates/admin/form/form.html',
    'form/templates/admin/form/index.html',
    'form/templates/admin/form/submission_detail.html',
    'form/templates/admin/form/submissions.html',
    'friend_link/templates/friend_link/form.html',
    'friend_link/templates/friend_link/index.html',
    'member/templates/admin/member/columns.html',
    'member/templates/admin/member/form.html',
    'member/templates/admin/member/index.html',
    'member/templates/admin/member/settings.html',
    'oss_storage/templates/oss_storage/settings.html',
    'product/templates/product/form.html',
    'product/templates/product/index.html',
    'recruit/templates/recruit/applications.html',
    'recruit/templates/recruit/form.html',
    'recruit/templates/recruit/index.html',
    'tutorial/templates/admin/tutorial/categories.html',
    'tutorial/templates/admin/tutorial/category_form.html',
    'tutorial/templates/admin/tutorial/form.html',
    'tutorial/templates/admin/tutorial/index.html',
]

FRONTEND_TEMPLATES = [
    'member/templates/frontend/center.html',
    'member/templates/frontend/forgot.html',
    'member/templates/frontend/login.html',
    'member/templates/frontend/password.html',
    'member/templates/frontend/profile.html',
    'member/templates/frontend/register.html',
    'product/templates/product/product_detail.html',
    'recruit/templates/recruit/jobs.html',
    'recruit/templates/recruit/job_detail.html',
    'tutorial/templates/frontend/tutorial_list.html',
    'tutorial/templates/frontend/tutorial_detail.html',
]

# 构建器局部模板：本身不含 BS4 专有写法时无需导入宏，仅做残留扫描
BUILDER_WIDGETS = [
    'banner/templates/builder/widgets/banner-hero.html',
    'product/templates/builder/widgets/product-list.html',
    'recruit/templates/builder/widgets/job-list.html',
    'tutorial/templates/builder/widgets/tutorial-list.html',
]

PLUGIN_SLUGS = [
    'analytics', 'auto_translate', 'banner', 'db_migrator', 'form',
    'friend_link', 'member', 'oss_storage', 'product', 'recruit', 'tutorial',
]

# 后台模板中禁止出现的 BS4 写法（后台固定 modern）
ADMIN_LEGACY_MARKERS = {
    'BS4 交互属性': re.compile(r'\bdata-(?:toggle|target|dismiss|parent|ride|slide|interval)='),
    'BS4 表单类': re.compile(
        r'\b(?:form-group|custom-control|custom-select|custom-file|form-control-file)\b'),
    'BS4 工具类': re.compile(
        r'\b(?:btn-default|btn-block|input-group-append|input-group-prepend'
        r'|dropdown-menu-right|no-gutters|float-right|float-left|text-right|text-left'
        r'|ml-auto|ml-[0-5]|mr-[0-5]|pl-[0-5]|pr-[0-5])\b'),
    'BS4 徽标': re.compile(
        r'\bbadge-(?:primary|secondary|success|danger|warning|info|light|dark)\b'),
    'icheck 旧控件': re.compile(r'\bicheck-'),
}

# 前台模板中禁止直接书写的 BS4 写法（legacy 分支只能出现在 _ui/stack.html 宏内）
FRONTEND_LEGACY_MARKERS = re.compile(
    r'\bdata-(?:toggle|target|dismiss)='
    r'|\bform-group\b|\bbtn-block\b|\btext-(?:right|left)\b'
    r'|\b(?:ml|mr|pl|pr)-[0-5]\b'
    r'|\bbadge-(?:primary|secondary|success|danger|warning|info|light|dark)\b')


@pytest.mark.frontend_ui
@pytest.mark.parametrize('rel', ADMIN_TEMPLATES)
def test_admin_plugin_templates_use_bs5_only(rel: str) -> None:
    text = (PLUGINS / rel).read_text(encoding='utf-8')
    offenders = []
    for label, pattern in ADMIN_LEGACY_MARKERS.items():
        match = pattern.search(text)
        if match:
            offenders.append(f'{label}: {match.group(0)}')
    assert not offenders, f'{rel} 仍含 BS4 写法：' + '；'.join(offenders)


@pytest.mark.frontend_ui
@pytest.mark.parametrize('rel', FRONTEND_TEMPLATES)
def test_frontend_plugin_templates_are_stack_aware(rel: str) -> None:
    text = (PLUGINS / rel).read_text(encoding='utf-8')
    # 构建器局部模板同样跟随主题栈
    assert "_ui/stack.html" in text, f'{rel} 未导入 _ui/stack.html 宏'
    match = FRONTEND_LEGACY_MARKERS.search(text)
    assert not match, f'{rel} 直接写了 BS4 标记：{match.group(0)}'


@pytest.mark.frontend_ui
@pytest.mark.parametrize('rel', BUILDER_WIDGETS)
def test_builder_widgets_contain_no_bs4_markers(rel: str) -> None:
    text = (PLUGINS / rel).read_text(encoding='utf-8')
    match = FRONTEND_LEGACY_MARKERS.search(text)
    assert not match, f'{rel} 直接写了 BS4 标记：{match.group(0)}'


@pytest.mark.frontend_ui
class TestStackMacros:
    """宏按 current_ui_stack 输出对应标记。"""

    _SRC = (
        "{% from '_ui/stack.html' import form_group, btn_block, badge, "
        "attr_toggle, attr_dismiss, attr_bs, close_btn, space, text_align, "
        "no_gutters, visually_hidden, embed_responsive, embed_item with context %}"
        "[{{ form_group() }}][{{ btn_block() }}][{{ badge('success') }}]"
        "[<a {{ attr_toggle('modal') }} {{ attr_dismiss('modal') }}></a>]"
        "[{{ close_btn() }}][{{ space('end', 2) }}][{{ text_align('end') }}]"
        "[{{ text_align('left') }}][<i {{ attr_bs('slide', 'prev') }}></i>]"
        "[{{ no_gutters() }}][{{ visually_hidden() }}]"
        "[{{ embed_responsive('16by9') }}][{{ embed_item() }}]"
    )

    def _render(self, app, stack: str) -> str:
        with app.test_request_context('/'):
            return app.jinja_env.from_string(self._SRC).render(current_ui_stack=stack)

    def test_modern_stack_outputs_bs5(self, app) -> None:
        html = self._render(app, 'modern')
        for expected in (
            'mb-3', 'w-100', 'text-bg-success', 'data-bs-toggle="modal"',
            'data-bs-dismiss="modal"', 'btn-close', 'me-2', 'text-end',
            'text-start', 'data-bs-slide="prev"', 'g-0', 'visually-hidden',
            'ratio ratio-16x9',
        ):
            assert expected in html, f'modern 栈缺少 {expected}：{html}'

    def test_legacy_stack_outputs_bs4(self, app) -> None:
        html = self._render(app, 'legacy')
        for expected in (
            'form-group', 'btn-block', 'badge-success', 'data-toggle="modal"',
            'data-dismiss="modal"', 'class="close"', 'mr-2', 'text-right',
            'text-left', 'data-slide="prev"', 'no-gutters', 'sr-only',
            'embed-responsive embed-responsive-16by9', 'embed-responsive-item',
        ):
            assert expected in html, f'legacy 栈缺少 {expected}：{html}'


@pytest.mark.frontend_ui
@pytest.mark.parametrize('slug', PLUGIN_SLUGS)
def test_plugin_version_bumped(app, slug: str) -> None:
    """模板契约变更：插件主版本升到 2.0.0，且实例与 manifest 一致。"""
    from app.plugin_system import get_plugin_records

    with app.app_context():
        records = {r['slug']: r for r in get_plugin_records()}
    assert slug in records, f'插件未加载：{slug}'
    assert records[slug]['version'] == '2.0.0'
