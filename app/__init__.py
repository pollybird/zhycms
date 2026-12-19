"""Flask 应用包：保留 create_app / admin_url_for 兼容导出。

实现拆分至：
- app.factory            应用工厂与请求钩子编排
- app.core.*             模板/JSON 沙箱、后台前缀、CSP
- app.startup.*          迁移引导、调度器、运行时配置
- app.utils.bootstrap    默认数据与演示内容
"""
from __future__ import annotations

from .core.admin_urls import admin_url_for
from .core.csp import _build_csp
from .core.flask_ext import _TemplateRequestProxy
from .factory import create_app
from .startup.runtime import _resolve_redis_url
from .startup.scheduler import _acquire_scheduler_leadership, _setup_scheduler

__all__ = ['create_app', 'admin_url_for']
