"""站点管理（v3.3.6 包化）。

路由仍注册于共享 admin_bp，endpoint 为函数名，url_for('admin.site_*') 不变。
按职责拆分：helpers（校验/审计/计数辅助）、crud、clone、backup、batch、webhook。
"""
from __future__ import annotations

from . import helpers as _helpers  # noqa: F401
from . import crud as _crud  # noqa: F401
from . import clone as _clone  # noqa: F401
from . import backup as _backup  # noqa: F401
from . import batch as _batch  # noqa: F401
from . import webhook as _webhook  # noqa: F401

from .helpers import *  # noqa: F401,F403
from .crud import *  # noqa: F401,F403
from .clone import *  # noqa: F401,F403
from .backup import *  # noqa: F401,F403
from .batch import *  # noqa: F401,F403
from .webhook import *  # noqa: F401,F403
