"""初始化数据库默认数据与演示内容。

支持两套演示数据：
- generate_demo_data('manufacturing') 制造业演示数据
- generate_demo_data('service')        服务业演示数据

所有公司名称、品牌名称均为虚构，与现实企业无关。
"""
from __future__ import annotations

from .admin_user import create_admin
from .demo import generate_demo_data
from .settings import init_default_settings

__all__ = ['init_default_settings', 'create_admin', 'generate_demo_data']
