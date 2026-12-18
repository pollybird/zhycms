"""制造业演示数据（中文）。"""
from __future__ import annotations

from datetime import datetime, timedelta

from ....extensions import db
from ....models.column import Column
from ....models.fragment import Fragment, FragmentGroup
from ....models.setting import Setting
from .base import _DEMO_IMG, _add_article


# ============================================================
# 制造业演示数据：虚构企业「瑞景精工有限公司」
# ============================================================

def _generate_manufacturing_demo() -> None:
    """制造业演示数据：精密机械制造企业。"""
    now = datetime.now()

    company = '瑞景精工有限公司'
    brand = '瑞景精工'

    # 更新站点设置：site_name/footer_copyright 为前台“网站名称/企业版权”，写入企业信息。
    # 后台的 CMS 名称与版权由 Setting.CMS_NAME / CMS_COPYRIGHT 固定，不受此处影响。
    Setting.set('site_name', company)
    Setting.set('site_subtitle', '专注精密机械制造二十余年')
    Setting.set('footer_copyright', f'版权所有 © {company}')
    Setting.set('site_theme', 'manufacturing')
    Setting.set('seo_title', f'{brand} - 精密机械制造专家')
    Setting.set('seo_keywords', '精密机械,零部件加工,自动化设备,智能制造')
    Setting.set('seo_description', f'{brand}专注于精密机械零部件研发与制造，提供自动化设备与一站式解决方案。')

    # ============ 栏目结构 ============
    about = Column(name='关于我们', slug='about', type='page', sort_order=100,
                   is_enabled=True, parent_mode='first_child',
                   summary=f'了解{brand}的发展历程与企业理念',
                   page_content=_mfg_about_content())
    db.session.add(about)

    news = Column(name='新闻中心', slug='news', type='list', sort_order=90,
                  is_enabled=True, parent_mode='first_child',
                  summary='企业新闻与行业动态', page_size=10)
    db.session.add(news)

    company_news = Column(name='公司新闻', slug='company-news', type='list',
                          parent_id=None, sort_order=95, is_enabled=True,
                          parent_mode='first_child', page_size=10,
                          summary='公司内部新闻动态')
    industry_news = Column(name='行业动态', slug='industry-news', type='list',
                           parent_id=None, sort_order=90, is_enabled=True,
                           parent_mode='first_child', page_size=10,
                           summary='行业前沿资讯')
    db.session.add_all([company_news, industry_news])
    db.session.flush()
    company_news.parent_id = news.id
    industry_news.parent_id = news.id

    products = Column(name='产品中心', slug='products', type='list', sort_order=80,
                      is_enabled=True, parent_mode='list_children',
                      summary='我们的产品与解决方案', page_size=12)
    db.session.add(products)

    precision_parts = Column(name='精密零部件', slug='precision-parts', type='list',
                             sort_order=95, is_enabled=True,
                             parent_mode='first_child', page_size=12,
                             summary='高精度机械零部件')
    automation = Column(name='自动化设备', slug='automation', type='list',
                        sort_order=90, is_enabled=True,
                        parent_mode='first_child', page_size=12,
                        summary='工业自动化设备与生产线')
    db.session.add_all([precision_parts, automation])
    db.session.flush()
    precision_parts.parent_id = products.id
    automation.parent_id = products.id

    service = Column(name='服务支持', slug='service', type='page', sort_order=70,
                     is_enabled=True, parent_mode='first_child',
                     summary='专业的技术服务与售后支持',
                     page_content=_mfg_service_content())
    db.session.add(service)

    contact = Column(name='联系我们', slug='contact', type='page', sort_order=60,
                     is_enabled=True, parent_mode='first_child',
                     summary='联系方式与地址信息',
                     page_content=_mfg_contact_content())
    db.session.add(contact)

    db.session.flush()

    # ============ 公司新闻文章 ============
    _add_article(company_news, f'{brand}通过ISO 9001质量管理体系认证',
                 f'近日，{company}正式通过ISO 9001:2015质量管理体系认证，标志着公司在质量管理方面获得权威认可。',
                 _mfg_news_content_1(), now - timedelta(days=2), sort_order=100,
                 cover=f'{_DEMO_IMG}/mfg_news1.jpg')
    _add_article(company_news, '我司新增五轴加工中心，产能提升40%',
                 '为满足日益增长的客户订单需求，公司新引进两台五轴联动加工中心，产能进一步提升。',
                 _mfg_news_content_2(), now - timedelta(days=5), sort_order=90,
                 cover=f'{_DEMO_IMG}/mfg_news2.jpg')
    _add_article(company_news, '2026年度技术交流大会圆满召开',
                 '本次大会以"精益制造·智造未来"为主题，全体员工共同探讨技术发展方向。',
                 _mfg_news_content_3(), now - timedelta(days=10), sort_order=80,
                 cover=f'{_DEMO_IMG}/mfg_news3.jpg')

    # ============ 行业动态文章 ============
    _add_article(industry_news, '工信部发布智能制造发展规划（2026-2030）',
                 '工业和信息化部近日发布智能制造发展规划，提出多项支持政策。',
                 _mfg_industry_content_1(), now - timedelta(days=3), sort_order=100)
    _add_article(industry_news, '工业4.0浪潮下，中小企业如何迈向智能制造',
                 '随着工业4.0的深入推进，越来越多的制造企业开始探索智能化转型路径。',
                 _mfg_industry_content_2(), now - timedelta(days=7), sort_order=90)
    _add_article(industry_news, '高端装备制造业保持稳健增长态势',
                 '根据最新市场研究报告，高端装备制造业保持稳健增长态势。',
                 _mfg_industry_content_3(), now - timedelta(days=12), sort_order=80)

    # ============ 精密零部件文章 ============
    _add_article(precision_parts, '高精度主轴',
                 '适用于数控机床的高精度主轴，回转精度≤0.003mm。',
                 _mfg_product_shaft(), now - timedelta(days=1), sort_order=100,
                 cover=f'{_DEMO_IMG}/mfg_product_a.jpg')
    _add_article(precision_parts, '精密齿轮组件',
                 '采用优质合金钢材料，经过渗碳淬火工艺，传动平稳、噪音低。',
                 _mfg_product_gear(), now - timedelta(days=4), sort_order=90,
                 cover=f'{_DEMO_IMG}/mfg_product_b.jpg')

    # ============ 自动化设备文章 ============
    _add_article(automation, '自动化装配生产线',
                 '为电子、汽车零部件等行业定制的自动化装配生产线。',
                 _mfg_product_line(), now - timedelta(days=2), sort_order=100,
                 cover=f'{_DEMO_IMG}/mfg_factory.jpg')
    _add_article(automation, '工业机器人工作站',
                 '六轴工业机器人工作站，支持焊接、搬运、码垛等多种工艺。',
                 _mfg_product_robot(), now - timedelta(days=6), sort_order=90,
                 cover=f'{_DEMO_IMG}/mfg_workshop.jpg')

    # ============ 碎片 ============
    _mfg_init_fragments(company, brand)

    db.session.commit()


# ============ 制造业内容 ============

def _mfg_about_content() -> str:
    return '''<p>瑞景精工有限公司成立于2003年，是一家专注于精密机械零部件研发与制造的高新技术企业，总部位于长三角制造业核心区域。</p>
<h3>公司简介</h3>
<p>瑞景精工致力于为装备制造、汽车工业、电子信息等行业提供高品质的精密零部件与自动化解决方案。公司占地3万平方米，拥有现代化恒温车间与完善的检测中心，员工300余人，其中技术研发团队40余人。</p>
<h3>企业文化</h3>
<p>我们秉承"精益求精·匠心制造"的理念，以品质为生命，以创新为动力，持续为客户创造价值。</p>
<h3>业务范围</h3>
<ul>
  <li>精密机械零部件加工（CNC车铣、五轴加工）</li>
  <li>工业自动化设备研发与集成</li>
  <li>非标定制装备设计与制造</li>
  <li>机械装配与测试服务</li>
  <li>技术咨询服务</li>
</ul>
<h3>企业愿景</h3>
<p>成为国内领先的精密制造解决方案提供商，助力中国制造业转型升级。</p>'''


def _mfg_service_content() -> str:
    return '''<h3>服务承诺</h3>
<p>我们提供 7×24 小时技术支持服务，承诺工作时间内 2 小时响应，紧急问题 4 小时内提供解决方案。</p>
<h3>服务内容</h3>
<ul>
  <li><strong>售前咨询</strong>：根据客户需求提供专业选型建议与方案设计</li>
  <li><strong>售中支持</strong>：全程跟踪订单进度，提供技术交底</li>
  <li><strong>售后维护</strong>：设备安装调试、操作培训、定期回访</li>
  <li><strong>备件供应</strong>：长期供应原厂备件，保证设备稳定运行</li>
  <li><strong>技术升级</strong>：根据工艺发展提供设备升级方案</li>
</ul>
<h3>联系方式</h3>
<p>技术服务热线：400-888-8888<br>
服务邮箱：service@ruijing-jinggong.com</p>'''


def _mfg_contact_content() -> str:
    return '''<h3>联系我们</h3>
<p><strong>公司名称：</strong>瑞景精工有限公司</p>
<p><strong>地　　址：</strong>江苏省苏州市工业园区XX路XX号</p>
<p><strong>电　　话：</strong>0512-88888888</p>
<p><strong>传　　真：</strong>0512-88888889</p>
<p><strong>服务热线：</strong>400-888-8888</p>
<p><strong>邮　　箱：</strong>contact@ruijing-jinggong.com</p>
<p><strong>邮　　编：</strong>215000</p>
<p><strong>工作时间：</strong>周一至周五 8:30-17:30</p>'''


def _mfg_news_content_1() -> str:
    return f'''<p>近日，经权威认证机构审核，瑞景精工有限公司正式通过 ISO 9001:2015 质量管理体系认证，标志着公司在质量管理方面获得权威认可。</p>
<p>ISO 9001 是国际通用的质量管理体系标准，其认证过程严格审核企业的设计开发、采购、生产、检验、销售服务等全过程。此次获评，是瑞景精工长期坚持质量第一方针的成果。</p>
<p>公司负责人表示，将以此次认证为契机，持续完善质量管理体系，为客户提供更优质的产品与服务。</p>'''


def _mfg_news_content_2() -> str:
    return '''<p>为满足日益增长的客户订单需求，公司近期新引进两台进口五轴联动加工中心，进一步提升了复杂零部件的加工能力。</p>
<p>新设备具备高刚性、高精度特点，可一次装夹完成多面加工，显著提升加工效率与一致性。投产后，公司精密零部件产能预计提升40%。</p>
<p>这是公司2026年度产能扩充计划的重要一步，未来还将根据市场需求持续投入先进设备。</p>'''


def _mfg_news_content_3() -> str:
    return '''<p>瑞景精工2026年度技术交流大会在总部圆满召开，本次大会以"精益制造·智造未来"为主题，全体员工参加了此次活动。</p>
<p>大会回顾了过去一年公司取得的成绩，并对优秀团队和个人进行了表彰。技术部门负责人分享了精密加工领域的前沿趋势，多个项目团队进行了工艺改进案例分享。</p>
<p>公司总经理在总结发言中明确了新一年的发展方向，鼓励全体员工继续以技术创新为核心，为客户创造更大价值。</p>'''


def _mfg_industry_content_1() -> str:
    return '''<p>近日，工业和信息化部正式发布《智能制造发展规划（2026-2030年）》，提出到2030年实现制造业数字化、网络化、智能化全面普及的目标。</p>
<p>规划明确提出多项支持政策，包括加大技改投入、鼓励智能制造装备研发、推动工业互联网应用、加强人才培养等。规划特别强调要支持中小企业智能化改造，鼓励专业服务商提供整体解决方案。</p>
<p>业内专家表示，该规划的发布将为装备制造业带来新的发展机遇，尤其是高端装备与精密制造领域前景广阔。</p>'''


def _mfg_industry_content_2() -> str:
    return '''<p>随着工业4.0的深入推进，越来越多的制造企业开始探索智能化转型路径。智能制造已成为提升企业竞争力的关键。</p>
<p>目前，智能制造在中小企业中的应用场景主要包括：数字化车间、智能产线、设备远程监控、质量追溯等。通过智能化改造，企业可以显著提升生产效率，降低运营成本。</p>
<p>专家指出，中小企业在智能制造转型方面面临资金、人才等挑战，建议分阶段实施，优先选择回报周期短的项目。</p>'''


def _mfg_industry_content_3() -> str:
    return '''<p>根据最新发布的市场研究报告，高端装备制造业保持稳健增长态势，成为制造业转型升级的重要支撑。</p>
<p>报告显示，2025年高端装备制造业增加值同比增长超过10%，其中工业机器人、数控机床、自动化生产线等细分领域表现亮眼。政策支持与市场需求双轮驱动，行业景气度持续提升。</p>
<p>对于精密零部件制造企业而言，高端装备的快速发展意味着更多配套机会与更高技术要求。</p>'''


def _mfg_product_shaft() -> str:
    return '''<h3>产品简介</h3>
<p>高精度主轴是数控机床的核心部件，采用优质合金钢材料，经过精密磨削与动平衡校正，回转精度≤0.003mm。</p>
<h3>技术参数</h3>
<ul>
  <li>主轴直径：φ40 - φ200mm（可定制）</li>
  <li>回转精度：≤0.003mm</li>
  <li>径向跳动：≤0.005mm</li>
  <li>最高转速：8000 rpm</li>
  <li>表面粗糙度：Ra 0.4</li>
  <li>动平衡等级：G2.5</li>
</ul>
<h3>应用领域</h3>
<p>广泛应用于数控车床、加工中心、磨床等精密机床，以及精密测量设备。</p>'''


def _mfg_product_gear() -> str:
    return '''<h3>产品简介</h3>
<p>精密齿轮组件采用优质合金钢材料，经过渗碳淬火工艺，齿轮精度可达 GB/T 10095 5级，传动平稳、噪音低、寿命长。</p>
<h3>技术参数</h3>
<ul>
  <li>模数：1 - 8（可定制）</li>
  <li>齿轮精度：5级（GB/T 10095）</li>
  <li>材料：20CrMnTi / 42CrMo</li>
  <li>热处理：渗碳淬火 HRC58-62</li>
  <li>表面处理：喷丸、磷化等可选</li>
</ul>
<h3>应用领域</h3>
<p>适用于工业机器人、精密减速机、自动化生产线、机床传动系统等场景。</p>'''


def _mfg_product_line() -> str:
    return '''<h3>产品简介</h3>
<p>自动化装配生产线为电子、汽车零部件等行业定制设计，集成上料、装配、检测、下料等工序，实现全自动化生产。</p>
<h3>系统特点</h3>
<ul>
  <li>模块化设计，可根据工艺灵活组合</li>
  <li>配备视觉检测系统，保证装配质量</li>
  <li>支持多品种切换，柔性化生产</li>
  <li>节拍时间可低至 3 秒/件</li>
  <li>集成 MES 系统，实现生产数据追溯</li>
</ul>
<h3>应用案例</h3>
<p>已成功应用于汽车传感器装配、电子连接器装配、家电控制器装配等多个领域。</p>'''


def _mfg_product_robot() -> str:
    return '''<h3>产品简介</h3>
<p>六轴工业机器人工作站支持焊接、搬运、码垛、涂胶等多种工艺，可根据客户工艺需求定制末端执行器与工装夹具。</p>
<h3>技术规格</h3>
<ul>
  <li>负载：10kg - 200kg 可选</li>
  <li>臂展：1.4m - 3.1m 可选</li>
  <li>重复定位精度：±0.05mm</li>
  <li>支持离线编程与示教编程</li>
  <li>集成安全防护系统</li>
</ul>
<h3>应用场景</h3>
<p>汽车制造、金属加工、电子装配、物流仓储等行业。</p>'''


def _mfg_init_fragments(company: str, brand: str) -> None:
    """初始化碎片数据（制造业）。"""
    grp_contact = FragmentGroup(name='联系方式', sort_order=100)
    grp_home = FragmentGroup(name='首页内容', sort_order=90)
    db.session.add_all([grp_contact, grp_home])
    db.session.flush()

    fragments = [
        Fragment(name='客服电话', slug='contact_phone', group_id=grp_contact.id,
                 field_type='text', value='400-888-8888', sort_order=100, is_enabled=True),
        Fragment(name='客服邮箱', slug='contact_email', group_id=grp_contact.id,
                 field_type='text', value='contact@ruijing-jinggong.com', sort_order=90, is_enabled=True),
        Fragment(name='公司地址', slug='contact_address', group_id=grp_contact.id,
                 field_type='textarea',
                 value='江苏省苏州市工业园区XX路XX号', sort_order=80, is_enabled=True),
        Fragment(name='ICP备案号', slug='icp', group_id=grp_contact.id,
                 field_type='text', value='苏ICP备2026000000号', sort_order=70, is_enabled=True),
        Fragment(name='微信二维码', slug='wechat_qrcode', group_id=grp_contact.id,
                 field_type='image', value='', sort_order=60, is_enabled=True),

        Fragment(name='首页公告', slug='home_notice', group_id=grp_home.id,
                 field_type='richtext',
                 value=f'<p>欢迎访问{company}官方网站！专注精密机械制造二十余年。</p>',
                 sort_order=100, is_enabled=True),
        # 首页轮播图 v2.2.0 起由 banner 插件演示钩子生成（home-hero 分组），
        # 不再写入 home_banner_* 碎片
    ]
    db.session.add_all(fragments)

