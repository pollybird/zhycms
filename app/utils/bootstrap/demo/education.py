"""教育行业演示数据。"""
from __future__ import annotations

from datetime import datetime, timedelta

from ....extensions import db
from ....models.column import Column
from ....models.fragment import Fragment, FragmentGroup
from ....models.setting import Setting
from .base import _DEMO_IMG, _add_article


# ============================================================
# 教育行业演示数据：虚构机构「启明教育培训学校」（v2.6.3）
# ============================================================

def _generate_education_demo() -> None:
    """教育行业演示数据：K12 课外辅导与素质教育培训机构。"""
    now = datetime.now()

    school = '启明教育培训学校'
    brand = '启明教育'

    Setting.set('site_name', school)
    Setting.set('site_subtitle', '用心做教育，用爱育未来')
    Setting.set('footer_copyright', f'版权所有 © {school}')
    Setting.set('site_theme', 'education')
    Setting.set('seo_title', f'{brand} - 专注K12课外辅导与素质教育')
    Setting.set('seo_keywords', '教育培训,课外辅导,少儿编程,英语口语,数学思维,素质教育')
    Setting.set('seo_description', f'{brand}专注K12课外辅导，提供少儿编程、英语口语、数学思维等素质教育课程，助力孩子全面成长。')

    # ============ 栏目结构 ============
    about = Column(name='关于我们', slug='about', type='page', sort_order=100,
                   is_enabled=True, parent_mode='first_child',
                   summary=f'了解{brand}的办学理念与师资团队',
                   page_content=f'<h3>关于{brand}</h3><p>{brand}成立于2010年，是一家专注于K12课外辅导与素质教育的综合性培训机构。'
                               f'学校秉承"用心做教育，用爱育未来"的办学理念，致力于为6-18岁学生提供优质的教育服务。</p>'
                               f'<p>我们拥有一支经验丰富、富有爱心的教师团队，开设少儿编程、英语口语、数学思维等特色课程，'
                               f'采用小班教学与个性化辅导相结合的模式，关注每一位学生的成长。</p>')
    db.session.add(about)

    courses = Column(name='课程中心', slug='courses', type='list', sort_order=90,
                     is_enabled=True, parent_mode='list_children',
                     summary='丰富的素质教育课程', page_size=12)
    db.session.add(courses)

    coding = Column(name='少儿编程', slug='coding', type='list',
                    sort_order=95, is_enabled=True,
                    parent_mode='first_child', page_size=12,
                    summary='Scratch / Python 编程启蒙')
    english = Column(name='英语口语', slug='oral-english', type='list',
                     sort_order=90, is_enabled=True,
                     parent_mode='first_child', page_size=12,
                     summary='外教口语与听力训练')
    math = Column(name='数学思维', slug='math-thinking', type='list',
                  sort_order=85, is_enabled=True,
                  parent_mode='first_child', page_size=12,
                  summary='逻辑思维与奥数启蒙')
    db.session.add_all([coding, english, math])
    db.session.flush()
    coding.parent_id = courses.id
    english.parent_id = courses.id
    math.parent_id = courses.id

    teachers = Column(name='师资力量', slug='teachers', type='list', sort_order=80,
                      is_enabled=True, parent_mode='first_child',
                      summary='优秀教师团队介绍', page_size=12)
    db.session.add(teachers)

    news = Column(name='校园动态', slug='campus-news', type='list', sort_order=70,
                  is_enabled=True, parent_mode='first_child',
                  summary='学校新闻与活动', page_size=10)
    db.session.add(news)

    contact = Column(name='联系我们', slug='contact', type='page', sort_order=60,
                     is_enabled=True, parent_mode='first_child',
                     summary='校区地址与联系方式',
                     page_content=f'<h3>联系我们</h3><p><strong>校区地址：</strong>泰州市海陵区教育路88号</p>'
                               f'<p><strong>咨询电话：</strong>0523-8888-6666</p>'
                               f'<p><strong>电子邮箱：</strong>contact@qiming-edu.example.com</p>'
                               f'<p><strong>营业时间：</strong>周一至周日 8:30 - 21:00</p>')
    db.session.add(contact)

    db.session.flush()

    # ============ 课程文章 ============
    _add_article(coding, 'Scratch 图形化编程启蒙班',
                 '适合7-12岁，从零开始学习编程思维',
                 f'<p>{brand}少儿编程课程采用 Scratch 图形化编程语言，让孩子在游戏化学习中掌握编程思维。</p>'
                 f'<p>课程内容：动画制作、游戏设计、数学逻辑</p>',
                 now, sort_order=100)
    _add_article(coding, 'Python 青少年编程进阶',
                 '适合12-16岁，Python语言基础与项目实践',
                 f'<p>从Python基础语法到完整项目开发，培养孩子的逻辑思维与问题解决能力。</p>',
                 now, sort_order=90)
    _add_article(english, '外教英语口语精品班',
                 '小班教学，纯外教沉浸式口语训练',
                 f'<p>由经验丰富的外教授课，注重听说能力培养，让孩子敢说、会说、爱说英语。</p>',
                 now, sort_order=100)
    _add_article(math, '数学思维训练班',
                 '逻辑思维培养，奥数启蒙',
                 f'<p>通过趣味数学题与思维游戏，培养孩子的逻辑推理能力与数学兴趣。</p>',
                 now, sort_order=100)

    # ============ 师资文章 ============
    _add_article(teachers, '金牌教师团队介绍',
                 '经验丰富、富有爱心的教师队伍',
                 f'<p>{brand}拥有一支由名校毕业生和资深教育工作者组成的教师团队，平均教龄8年以上。</p>',
                 now, sort_order=100)

    # ============ 校园动态文章 ============
    _add_article(news, f'{brand}2026年春季招生开始啦',
                 '新学期课程全面升级，报名享优惠',
                 f'<p>{brand}2026年春季招生正式启动！少儿编程、英语口语、数学思维等课程全面升级。</p>',
                 now, sort_order=100)
    _add_article(news, '校园编程大赛圆满落幕',
                 '我校学员在市级编程比赛中获奖',
                 f'<p>在刚刚结束的泰州市青少年编程大赛中，我校学员取得了优异成绩。</p>',
                 now, sort_order=90)

    db.session.commit()

