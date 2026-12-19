"""前台视图（v3.3.6 包化）。

路由注册于 frontend_bp，endpoint 不变；_build_nav/_seo/check_site_status 等
辅助函数继续可由 app.frontend.views 导入（errors.py、页面构建、工厂依赖）。
按职责拆分：helpers（缓存/SEO/导航）、status（站点状态钩子）、home、content、
misc（验证码/主题资源/搜索/站点地图）、health（健康检查）。
"""
from __future__ import annotations

from . import helpers as _helpers  # noqa: F401
from . import status as _status  # noqa: F401
from . import home as _home  # noqa: F401
from . import content as _content  # noqa: F401
from . import misc as _misc  # noqa: F401
from . import health as _health  # noqa: F401

from .helpers import *  # noqa: F401,F403
from .status import *  # noqa: F401,F403
from .home import *  # noqa: F401,F403
from .content import *  # noqa: F401,F403
from .misc import *  # noqa: F401,F403
from .health import *  # noqa: F401,F403
