"""餐饮行业演示数据。"""
from __future__ import annotations

from datetime import datetime, timedelta

from ....extensions import db
from ....models.column import Column
from ....models.fragment import Fragment, FragmentGroup
from ....models.setting import Setting
from .base import _DEMO_IMG, _add_article


# ============================================================
# 餐饮行业演示数据：虚构餐厅「鲜味居酒楼」（v2.6.3）
# ============================================================

def _generate_catering_demo() -> None:
    """餐饮行业演示数据：中餐馆/酒楼。"""
    now = datetime.now()

    restaurant = '鲜味居酒楼'
    brand = '鲜味居'

    Setting.set('site_name', restaurant)
    Setting.set('site_subtitle', '传承经典味道，款待八方来客')
    Setting.set('footer_copyright', f'版权所有 © {restaurant}')
    Setting.set('site_theme', 'catering')
    Setting.set('seo_title', f'{brand} - 经典本帮菜与特色餐饮')
    Setting.set('seo_keywords', '中餐,本帮菜,特色菜,酒楼,宴席预订,餐饮')
    Setting.set('seo_description', f'{brand}传承经典本帮菜，提供特色菜品与宴席预订服务，选用新鲜食材，匠心烹制。')

    # ============ 栏目结构 ============
    about = Column(name='关于我们', slug='about', type='page', sort_order=100,
                   is_enabled=True, parent_mode='first_child',
                   summary=f'了解{brand}的历史与特色',
                   page_content=f'<h3>关于{brand}</h3><p>{brand}始创于1998年，是一家以本帮菜为主的特色酒楼。'
                               f'二十余年来，我们坚持选用新鲜食材，传承经典烹饪技艺，为顾客呈现地道美味。</p>'
                               f'<p>酒楼环境雅致，设有多个包间，适合家庭聚餐、商务宴请与各类宴席。</p>')
    db.session.add(about)

    dishes = Column(name='招牌菜品', slug='dishes', type='list', sort_order=90,
                    is_enabled=True, parent_mode='list_children',
                    summary='精选招牌菜式', page_size=12)
    db.session.add(dishes)

    hot = Column(name='热菜系列', slug='hot-dishes', type='list',
                 sort_order=95, is_enabled=True,
                 parent_mode='first_child', page_size=12,
                 summary='招牌热菜')
    cold = Column(name='凉菜系列', slug='cold-dishes', type='list',
                  sort_order=90, is_enabled=True,
                  parent_mode='first_child', page_size=12,
                  summary='开胃凉菜')
    soup = Column(name='汤品系列', slug='soups', type='list',
                  sort_order=85, is_enabled=True,
                  parent_mode='first_child', page_size=12,
                  summary='滋补汤品')
    db.session.add_all([hot, cold, soup])
    db.session.flush()
    hot.parent_id = dishes.id
    cold.parent_id = dishes.id
    soup.parent_id = dishes.id

    stores = Column(name='门店信息', slug='stores', type='page', sort_order=80,
                    is_enabled=True, parent_mode='first_child',
                    summary='门店地址与营业时间',
                    page_content=f'<h3>门店信息</h3><p><strong>总店地址：</strong>泰州市海陵区美食街18号</p>'
                               f'<p><strong>订座电话：</strong>0523-8666-8888</p>'
                               f'<p><strong>营业时间：</strong>10:00 - 22:00（全年无休）</p>'
                               f'<p><strong>包间数量：</strong>12间（可容纳10-20人）</p>')
    db.session.add(stores)

    news = Column(name='美食资讯', slug='food-news', type='list', sort_order=70,
                  is_enabled=True, parent_mode='first_child',
                  summary='新品上市与优惠活动', page_size=10)
    db.session.add(news)

    contact = Column(name='联系我们', slug='contact', type='page', sort_order=60,
                     is_enabled=True, parent_mode='first_child',
                     summary='订座与联系方式',
                     page_content=f'<h3>联系我们</h3><p><strong>订座热线：</strong>0523-8666-8888</p>'
                               f'<p><strong>门店地址：</strong>泰州市海陵区美食街18号</p>'
                               f'<p><strong>营业时间：</strong>10:00 - 22:00</p>'
                               f'<p><strong>宴席预订：</strong>欢迎来电咨询各类宴席包桌服务</p>')
    db.session.add(contact)

    db.session.flush()

    # ============ 菜品文章 ============
    _add_article(hot, '红烧狮子头',
                 '淮扬经典，肥而不腻',
                 f'<p>{brand}招牌红烧狮子头，选用三分肥七分瘦五花肉，手工剁制，慢火细炖。</p>',
                 now, sort_order=100)
    _add_article(hot, '松鼠桂鱼',
                 '外酥里嫩，酸甜可口',
                 f'<p>经典苏帮菜，桂鱼改刀炸至金黄，浇上秘制酸甜酱汁。</p>',
                 now, sort_order=90)
    _add_article(cold, '水晶肴肉',
                 '晶莹剔透，入口即化',
                 f'<p>选用猪蹄髈肉，秘制腌制，切片晶莹剔透，蘸醋食用风味更佳。</p>',
                 now, sort_order=100)
    _add_article(soup, '佛跳墙',
                 '山珍海味，滋补养生',
                 f'<p>鲍鱼、海参、鱼翅等十余种食材，文火慢炖，汤浓味醇。</p>',
                 now, sort_order=100)

    # ============ 美食资讯文章 ============
    _add_article(news, f'{brand}2026年夜饭预订开始',
                 '除夕团圆饭，火热预订中',
                 f'<p>{brand}2026年年夜饭预订正式开始！多种套餐可选，包间有限，先到先得。</p>',
                 now, sort_order=100)
    _add_article(news, '秋季时令新菜上市',
                 '应季而食，尝鲜正当时',
                 f'<p>秋季时令新菜已上市，蟹粉豆腐、板栗烧鸡等应季佳肴等您品尝。</p>',
                 now, sort_order=90)

    db.session.commit()
