"""演示数据生成与清理编排。"""
from __future__ import annotations

from flask import current_app

from ....extensions import db
from ....models.article import Article, ArticleFieldValue
from ....models.column import Column, ColumnField, ColumnFieldValue
from ....models.fragment import Fragment, FragmentGroup
from .builder_layouts import _seed_builder_demo_layouts
from .catering import _generate_catering_demo
from .education import _generate_education_demo
from .manufacturing_en import _generate_manufacturing_demo_en
from .manufacturing_zh import _generate_manufacturing_demo
from .service import _generate_service_demo


def generate_demo_data(industry: str = 'manufacturing') -> None:
    """生成演示数据。

    industry: 'manufacturing' 制造业 / 'service' 服务业
              'manufacturing_en' 英文制造业
              'education' 教育行业（v2.6.3）
              'catering' 餐饮行业（v2.6.3）
    """
    _clean_demo_data()
    if industry == 'service':
        _generate_service_demo()
    elif industry == 'manufacturing_en':
        _generate_manufacturing_demo_en()
    elif industry == 'education':
        _generate_education_demo()
    elif industry == 'catering':
        _generate_catering_demo()
    else:
        _generate_manufacturing_demo()
    _seed_builder_demo_layouts()


def _clean_demo_data() -> None:
    """清理旧的演示数据（栏目/文章/碎片），保留用户与站点设置。

    友情链接/自定义表单改由对应插件演示数据钩子负责清理与重建。
    """
    # 按外键依赖顺序删除
    ArticleFieldValue.query.delete()
    Article.query.delete()
    ColumnFieldValue.query.delete()
    ColumnField.query.delete()
    # v3.0.0：构建记录外键指向 columns.id，须先于栏目删除
    try:
        from ....models.builder import BuilderRevision, BuilderPage
        BuilderRevision.query.delete()
        BuilderPage.query.delete()
    except Exception as e:
        db.session.rollback()
        current_app.logger.warning('清理演示构建记录失败：%s', e)
    Column.query.delete()
    Fragment.query.delete()
    FragmentGroup.query.delete()
    db.session.commit()
