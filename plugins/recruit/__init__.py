"""招聘插件（社区示例插件，非官方内置）。

目录结构：
  manifest.json          元数据（builtin=false，可上传/卸载）
  __init__.py            Plugin 类定义与实例（插件入口）
  models.py              RecruitJob / RecruitApplication 模型（导入即注册，启用时自动建表）
  admin.py               后台管理路由（岗位 CRUD + 申请管理，挂核心 admin_bp）
  frontend.py            recruit_jobs() / recruit_job_url() 模板函数
  frontend_routes.py     前台蓝本（岗位列表/详情/申请提交，动态 + 伪静态）
  templates/recruit/     后台页面 + 前台兜底模板（主题可覆盖）
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.plugin_api import PluginBase
from app.constants import Roles as _R

if TYPE_CHECKING:
    from flask import Blueprint
    from app.builder.registry import Widget

from . import admin as _admin       # noqa: F401  导入即注册后台路由（并引入 models）
from .frontend import recruit_job_url, recruit_jobs

logger = logging.getLogger(__name__)


class RecruitPlugin(PluginBase):
    slug = 'recruit'
    version = '1.1.0'
    author = 'ZhyCMS 社区示例'

    # ---- 声明式注册 ----
    permissions = [('recruit:manage', '招聘管理',
                    '招聘岗位维护与求职申请处理')]
    preset_role_grants = {
        _R.CONTENT_EDITOR: ['recruit:manage'],
        _R.CONTENT_AUDITOR: ['recruit:manage'],
    }

    # ---- 代码钩子 ----

    @property
    def name(self) -> str:
        return self._('招聘管理')

    @property
    def description(self) -> str:
        return self._(
            '招聘岗位发布与在线求职申请：岗位介绍、招聘截止时间、简历上传（word/excel/pdf），截止后自动关闭提交'
        )

    @property
    def audit_modules(self) -> list[tuple[str, str]]:
        return [('recruit', self._('招聘管理'))]

    def get_admin_menu(self) -> list[dict[str, str]]:
        return [
            {
                'label': self._('招聘岗位'),
                'endpoint': 'admin.recruit_job_index',
                'icon': 'fa-briefcase',
                'permission': 'recruit:manage',
                'active_prefix': 'recruit_job',
            },
            {
                'label': self._('求职申请'),
                'endpoint': 'admin.recruit_application_index',
                'icon': 'fa-user-graduate',
                'permission': 'recruit:manage',
                'active_prefix': 'recruit_app',
            },
        ]

    def get_frontend_menu(self) -> list[dict[str, str]]:
        """前台导航追加「招贤纳士」入口（插件启用时自动出现）。"""
        try:
            from flask import url_for
            url = url_for('recruit_frontend.job_list')
        except Exception as e:
            # 前台蓝本尚未注册时退回静态路径
            logger.warning('招聘前台菜单解析网址失败，回退 /jobs：%s', e)
            url = '/jobs'
        return [{'label': self._('招贤纳士'), 'url': url, 'target': ''}]

    def get_frontend_blueprint(self) -> Blueprint:
        from .frontend_routes import recruit_frontend
        return recruit_frontend

    def get_builder_widgets(self) -> list[type[Widget]]:
        from .builder_widgets import JobList
        return [JobList]

    def get_jinja_globals(self) -> dict[str, Any]:
        from .frontend import recruit_job_url, recruit_jobs
        return {
            'recruit_job_url': recruit_job_url,
            'recruit_jobs': recruit_jobs,
        }

    def get_jinja_fallbacks(self) -> dict[str, Any]:
        return {
            'recruit_job_url': '#',
            'recruit_jobs': [],
        }

    def get_search_provider(self) -> Any:
        """岗位进入全站搜索（v2.5.2）：索引/SQL 兜底/结果 URL 均由其负责。"""
        from .search import RecruitSearchProvider
        return RecruitSearchProvider()

    def on_disabled(self) -> None:
        """禁用后从全站搜索索引移除全部岗位（禁用后 SQL 兜底亦不再召回）。

        历史索引中的岗位文档需主动清除，否则索引检索仍会命中并导致
        详情链接 404；SQL 兜底因提供者已随门控失效，天然不再返回岗位。
        """
        try:
            from app.extensions import db
            from app.utils.search import get_backend
            from .models import RecruitJob
            backend = get_backend()
            ids = [row[0] for row in
                   db.session.query(RecruitJob.id).filter_by(is_deleted=False).all()]
            for jid in ids:
                backend.unindex_object('recruit_job', jid)
        except Exception as e:
            # 插件隔离：清理索引失败不影响禁用流程
            logger.warning('禁用招聘插件时清理搜索索引失败：%s', e)

    def get_sitemap_urls(self, site_id: int | None = None) -> list[dict[str, Any]]:
        """开放申请的岗位详情页收录（loc 为完整 URL）。

        v3.2.0 站群：按 site_id 仅输出当前站点岗位（None 表示不过滤）。
        """
        from flask import has_request_context, request
        from app.models.setting import Setting
        from .models import RecruitJob
        from .frontend import recruit_job_url

        base = request.url_root.rstrip('/') if has_request_context() else ''
        if not base:
            base = (Setting.get('site_url') or '').strip().rstrip('/')
        freq = Setting.get('seo_sitemap_changefreq_article') or 'monthly'
        prio = Setting.get('seo_sitemap_priority_article') or '0.6'
        urls: list[dict[str, Any]] = []
        q = RecruitJob.query.filter_by(is_enabled=True, is_deleted=False)
        if site_id is not None:
            q = q.filter_by(site_id=site_id)
        for j in q.order_by(RecruitJob.updated_at.desc()).limit(2000):
            urls.append({
                'loc': base + recruit_job_url(j),
                'lastmod': j.updated_at.strftime('%Y-%m-%d')
                if j.updated_at else '',
                'changefreq': freq,
                'priority': prio,
            })
        return urls


plugin = RecruitPlugin()
