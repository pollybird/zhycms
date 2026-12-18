"""服务业演示数据。"""
from __future__ import annotations

from datetime import datetime, timedelta

from ....extensions import db
from ....models.column import Column
from ....models.fragment import Fragment, FragmentGroup
from ....models.setting import Setting
from .base import _DEMO_IMG, _add_article


# ============================================================
# 服务业演示数据：虚构企业「云岚咨询管理有限公司」
# ============================================================

def _generate_service_demo() -> None:
    """服务业演示数据：企业管理咨询服务公司。"""
    now = datetime.now()

    company = '云岚咨询管理有限公司'
    brand = '云岚咨询'

    # 更新站点设置：site_name/footer_copyright 为前台“网站名称/企业版权”，写入企业信息。
    # 后台的 CMS 名称与版权由 Setting.CMS_NAME / CMS_COPYRIGHT 固定，不受此处影响。
    Setting.set('site_name', company)
    Setting.set('site_subtitle', '专业企业管理咨询服务商')
    Setting.set('footer_copyright', f'版权所有 © {company}')
    Setting.set('site_theme', 'service')
    Setting.set('seo_title', f'{brand} - 企业管理咨询专家')
    Setting.set('seo_keywords', '企业管理咨询,人力资源咨询,战略咨询,组织优化,培训服务')
    Setting.set('seo_description', f'{brand}提供战略咨询、人力资源、组织发展、企业培训等专业服务，助力企业持续成长。')

    # ============ 栏目结构 ============
    about = Column(name='关于我们', slug='about', type='page', sort_order=100,
                   is_enabled=True, parent_mode='first_child',
                   summary=f'了解{brand}的团队与服务理念',
                   page_content=_svc_about_content())
    db.session.add(about)

    news = Column(name='新闻动态', slug='news', type='list', sort_order=90,
                  is_enabled=True, parent_mode='first_child',
                  summary='公司动态与行业洞察', page_size=10)
    db.session.add(news)

    company_news = Column(name='公司动态', slug='company-news', type='list',
                          parent_id=None, sort_order=95, is_enabled=True,
                          parent_mode='first_child', page_size=10,
                          summary='公司内部动态')
    insights = Column(name='行业洞察', slug='industry-news', type='list',
                      parent_id=None, sort_order=90, is_enabled=True,
                      parent_mode='first_child', page_size=10,
                      summary='管理咨询行业前沿观点')
    db.session.add_all([company_news, insights])
    db.session.flush()
    company_news.parent_id = news.id
    insights.parent_id = news.id

    services = Column(name='服务项目', slug='services', type='list', sort_order=80,
                      is_enabled=True, parent_mode='list_children',
                      summary='我们的专业服务', page_size=12)
    db.session.add(services)

    strategy = Column(name='战略咨询', slug='strategy', type='list',
                      sort_order=95, is_enabled=True,
                      parent_mode='first_child', page_size=12,
                      summary='企业战略规划与落地')
    hr = Column(name='人力资源', slug='hr', type='list',
                sort_order=90, is_enabled=True,
                parent_mode='first_child', page_size=12,
                summary='人力资源体系建设')
    training = Column(name='企业培训', slug='training', type='list',
                      sort_order=85, is_enabled=True,
                      parent_mode='first_child', page_size=12,
                      summary='管理层与员工培训')
    db.session.add_all([strategy, hr, training])
    db.session.flush()
    strategy.parent_id = services.id
    hr.parent_id = services.id
    training.parent_id = services.id

    cases = Column(name='客户案例', slug='cases', type='list', sort_order=70,
                   is_enabled=True, parent_mode='first_child', page_size=12,
                   summary='我们的客户案例')
    db.session.add(cases)

    contact = Column(name='联系我们', slug='contact', type='page', sort_order=60,
                     is_enabled=True, parent_mode='first_child',
                     summary='联系方式与地址信息',
                     page_content=_svc_contact_content())
    db.session.add(contact)

    db.session.flush()

    # ============ 公司动态文章 ============
    _add_article(company_news, f'{brand}发布2026年企业管理咨询行业白皮书',
                 f'近日，{company}正式发布《2026企业管理咨询行业白皮书》，深度解析行业趋势。',
                 _svc_news_content_1(), now - timedelta(days=2), sort_order=100,
                 cover=f'{_DEMO_IMG}/svc_news1.jpg')
    _add_article(company_news, '我司新增深圳办公室，业务版图再扩展',
                 '为更好服务华南地区客户，公司深圳办公室正式投入运营。',
                 _svc_news_content_2(), now - timedelta(days=5), sort_order=90,
                 cover=f'{_DEMO_IMG}/svc_news2.jpg')
    _add_article(company_news, '2026年度咨询师大会圆满召开',
                 '本次大会以"智汇未来·共启新程"为主题，全体咨询师共同探讨行业发展。',
                 _svc_news_content_3(), now - timedelta(days=10), sort_order=80,
                 cover=f'{_DEMO_IMG}/svc_news3.jpg')

    # ============ 行业洞察文章 ============
    _add_article(insights, '数字化转型浪潮下，企业如何重塑组织能力',
                 '数字化转型不仅是技术升级，更是组织能力与人才体系的全面重塑。',
                 _svc_insight_content_1(), now - timedelta(days=3), sort_order=100)
    _add_article(insights, '新经济形势下，中小企业的人才战略',
                 '面对复杂多变的市场环境，中小企业如何吸引与留住核心人才。',
                 _svc_insight_content_2(), now - timedelta(days=7), sort_order=90)
    _add_article(insights, '从绩效管理到绩效赋能：HR的新角色',
                 '现代人力资源管理者正从考核者转变为业务伙伴与赋能者。',
                 _svc_insight_content_3(), now - timedelta(days=12), sort_order=80)

    # ============ 战略咨询文章 ============
    _add_article(strategy, '企业战略规划咨询',
                 '帮助企业明确发展方向，制定可落地的战略规划。',
                 _svc_service_strategy(), now - timedelta(days=1), sort_order=100,
                 cover=f'{_DEMO_IMG}/svc_meeting.jpg')
    _add_article(strategy, '商业模式设计与优化',
                 '通过商业模式画布等工具，帮助企业找到新的增长点。',
                 _svc_service_business_model(), now - timedelta(days=4), sort_order=90,
                 cover=f'{_DEMO_IMG}/svc_office.jpg')

    # ============ 人力资源文章 ============
    _add_article(hr, '人力资源体系建设',
                 '从组织架构、岗位体系到薪酬激励，打造完善的人力资源体系。',
                 _svc_service_hr(), now - timedelta(days=2), sort_order=100,
                 cover=f'{_DEMO_IMG}/svc_team.jpg')
    _add_article(hr, '股权激励方案设计',
                 '为成长型企业设计科学的股权激励方案，吸引并留住核心人才。',
                 _svc_service_equity(), now - timedelta(days=6), sort_order=90,
                 cover=f'{_DEMO_IMG}/svc_service_a.jpg')

    # ============ 企业培训文章 ============
    _add_article(training, '管理层领导力培训',
                 '针对中高层管理者设计的系统化领导力提升项目。',
                 _svc_service_leadership(), now - timedelta(days=3), sort_order=100,
                 cover=f'{_DEMO_IMG}/svc_service_b.jpg')

    # ============ 客户案例文章 ============
    _add_article(cases, '某科技企业组织优化项目',
                 '通过组织诊断与流程梳理，帮助客户提升运营效率30%。',
                 _svc_case_tech(), now - timedelta(days=8), sort_order=100,
                 cover=f'{_DEMO_IMG}/svc_office.jpg')
    _add_article(cases, '某制造企业数字化转型项目',
                 '协助客户完成从战略规划到落地实施的全流程数字化转型。',
                 _svc_case_mfg(), now - timedelta(days=15), sort_order=90,
                 cover=f'{_DEMO_IMG}/svc_meeting.jpg')

    # ============ 碎片 ============
    _svc_init_fragments(company, brand)

    db.session.commit()


# ============ 服务业内容 ============

def _svc_about_content() -> str:
    return '''<p>云岚咨询管理有限公司成立于2015年，是一家专注于企业管理咨询的专业服务机构，总部位于上海。</p>
<h3>公司简介</h3>
<p>云岚咨询致力于为成长型企业提供战略咨询、人力资源、组织发展、企业培训等专业服务。公司拥有一支由资深顾问与行业专家组成的团队，累计服务客户超过200家，覆盖制造、科技、金融、零售等多个行业。</p>
<h3>企业文化</h3>
<p>我们秉承"专业·务实·共创价值"的理念，以客户成功为使命，以专业能力为根基，与客户携手成长。</p>
<h3>服务范围</h3>
<ul>
  <li>战略咨询：战略规划、商业模式设计、业务转型</li>
  <li>人力资源：组织设计、薪酬绩效、股权激励</li>
  <li>企业培训：领导力、管理技能、专业能力</li>
  <li>组织发展：文化诊断、流程优化、变革管理</li>
  <li>数字化转型：业务诊断、流程重塑、系统选型</li>
</ul>
<h3>企业愿景</h3>
<p>成为最受企业信赖的管理咨询合作伙伴，助力中国成长型企业持续成长。</p>'''


def _svc_contact_content() -> str:
    return '''<h3>联系我们</h3>
<p><strong>公司名称：</strong>云岚咨询管理有限公司</p>
<p><strong>地　　址：</strong>上海市浦东新区XX路XX号XX大厦X楼</p>
<p><strong>电　　话：</strong>021-88888888</p>
<p><strong>传　　真：</strong>021-88888889</p>
<p><strong>服务热线：</strong>400-666-8888</p>
<p><strong>邮　　箱：</strong>contact@yunlan-consulting.com</p>
<p><strong>邮　　编：</strong>200120</p>
<p><strong>工作时间：</strong>周一至周五 9:00-18:00</p>'''


def _svc_news_content_1() -> str:
    return '''<p>近日，云岚咨询管理有限公司正式发布《2026企业管理咨询行业白皮书》，深度解析行业趋势与服务模式创新。</p>
<p>本白皮书基于对全国300余家企业调研数据，结合云岚咨询多年实战经验，从战略、人力、组织、数字化等维度系统分析了企业管理咨询行业的发展现状与未来趋势。</p>
<p>白皮书指出，随着经济环境变化与数字化转型深入，企业对管理咨询的需求正从单一项目向长期陪跑式服务转变，咨询机构需要具备更强的行业洞察与落地能力。</p>'''


def _svc_news_content_2() -> str:
    return '''<p>为更好服务华南地区客户，云岚咨询深圳办公室正式投入运营，标志着公司业务版图进一步扩展。</p>
<p>新办公室位于深圳市福田中心区，配备了完整的咨询团队与项目支持体系，可就近为珠三角地区客户提供战略咨询、人力资源、企业培训等全系列服务。</p>
<p>这是公司继北京、杭州之后设立的第三个区域办公室，未来还将根据业务发展需要继续完善全国服务网络。</p>'''


def _svc_news_content_3() -> str:
    return '''<p>云岚咨询2026年度咨询师大会在上海总部圆满召开，本次大会以"智汇未来·共启新程"为主题，全体咨询师共同参加了此次活动。</p>
<p>大会回顾了过去一年公司取得的成绩，并对优秀项目团队进行了表彰。多位资深合伙人分享了咨询服务方法论与典型案例，新入职顾问也进行了交流发言。</p>
<p>公司创始人在总结发言中明确了新一年的发展方向，鼓励全体顾问持续学习，以专业能力为客户创造更大价值。</p>'''


def _svc_insight_content_1() -> str:
    return '''<p>数字化转型已成为企业发展的必选项，但许多企业在转型过程中只关注技术升级，忽视了组织能力与人才体系的同步重塑，导致转型效果不及预期。</p>
<p>成功的数字化转型需要"技术+组织+人才"三位一体推进：在引入数字化工具的同时，重塑业务流程、调整组织架构、培养数字化人才。这对HR与管理层提出了新的要求。</p>
<p>建议企业从战略高度统筹数字化转型，避免技术先行、组织滞后的失衡局面。</p>'''


def _svc_insight_content_2() -> str:
    return '''<p>面对复杂多变的市场环境，中小企业在人才竞争上面临更大挑战。如何吸引与留住核心人才，成为决定企业能否持续成长的关键。</p>
<p>相比大型企业，中小企业难以单纯依靠薪酬竞争。更可行的路径是：清晰的成长愿景、灵活的发展空间、有竞争力的长期激励（如股权激励）、以及良好的企业文化。</p>
<p>建议中小企业从战略高度规划人才体系，将人才管理与企业发展战略紧密结合，避免临时性与被动应对。</p>'''


def _svc_insight_content_3() -> str:
    return '''<p>随着企业管理理念的演进，人力资源管理者的角色正在发生深刻变化：从传统的考核者，转变为业务伙伴与赋能者。</p>
<p>现代绩效管理不再局限于年度考核与打分，更强调持续反馈、能力发展与目标对齐。OKR、持续反馈、发展性评估等新工具日益普及。</p>
<p>这对HR的专业能力提出了更高要求：需要深入理解业务，具备数据洞察与变革推动能力，真正成为业务的战略合作伙伴。</p>'''


def _svc_service_strategy() -> str:
    return '''<h3>服务简介</h3>
<p>战略规划咨询帮助企业系统梳理内外部环境，明确发展方向与路径，制定可落地的战略规划。</p>
<h3>服务内容</h3>
<ul>
  <li>外部环境分析：宏观环境、行业趋势、竞争格局</li>
  <li>内部能力诊断：资源能力、组织能力、核心优势</li>
  <li>战略方向制定：愿景使命、业务定位、发展目标</li>
  <li>战略路径设计：业务组合、增长路径、关键举措</li>
  <li>战略落地保障：组织调整、资源规划、考核机制</li>
</ul>
<h3>服务成果</h3>
<p>《战略规划报告》《战略落地实施计划》《关键举措清单》</p>'''


def _svc_service_business_model() -> str:
    return '''<h3>服务简介</h3>
<p>通过商业模式画布等工具，帮助企业审视现有模式，找到新的增长点与价值创造方式。</p>
<h3>服务内容</h3>
<ul>
  <li>现有商业模式诊断</li>
  <li>客户价值主张重塑</li>
  <li>盈利模式设计</li>
  <li>关键资源与能力梳理</li>
  <li>新业务孵化路径</li>
</ul>
<h3>适用场景</h3>
<p>业务增长乏力、寻求第二曲线、进入新市场、应对行业变革等。</p>'''


def _svc_service_hr() -> str:
    return '''<h3>服务简介</h3>
<p>从组织架构、岗位体系到薪酬激励，帮助企业打造完善的人力资源体系，支撑业务发展。</p>
<h3>服务内容</h3>
<ul>
  <li>组织架构设计与优化</li>
  <li>岗位体系与职级体系搭建</li>
  <li>薪酬体系设计（岗位价值评估、薪酬结构、激励方案）</li>
  <li>绩效管理体系设计（KPI/OKR、考核流程、结果应用）</li>
  <li>任职资格与能力模型建设</li>
</ul>
<h3>服务成果</h3>
<p>《组织架构方案》《岗位说明书》《薪酬体系方案》《绩效管理制度》</p>'''


def _svc_service_equity() -> str:
    return '''<h3>服务简介</h3>
<p>为成长型企业设计科学的股权激励方案，吸引并留住核心人才，实现企业与员工共赢。</p>
<h3>服务内容</h3>
<ul>
  <li>股权激励模式选择（期权、限制性股票、分红权等）</li>
  <li>激励对象确定与额度分配</li>
  <li>行权条件与考核机制设计</li>
  <li>股权管理机制（退出、回购、转让等）</li>
  <li>法律文件与实施方案</li>
</ul>
<h3>适用对象</h3>
<p>拟上市企业、成长型科技企业、合伙人制企业等。</p>'''


def _svc_service_leadership() -> str:
    return '''<h3>服务简介</h3>
<p>针对中高层管理者设计的系统化领导力提升项目，帮助管理者从业务骨干成长为卓越领导。</p>
<h3>课程模块</h3>
<ul>
  <li>战略思维与商业洞察</li>
  <li>组织管理与团队建设</li>
  <li>人才识别与培养</li>
  <li>变革管理与文化塑造</li>
  <li>沟通与影响力</li>
</ul>
<h3>培训形式</h3>
<p>主题讲授、案例研讨、行动学习、教练辅导、复盘反思相结合，周期3-6个月。</p>'''


def _svc_case_tech() -> str:
    return '''<h3>项目背景</h3>
<p>某科技企业经过快速扩张后，组织架构臃肿、流程冗长、决策效率低下，影响业务发展。</p>
<h3>解决方案</h3>
<ul>
  <li>组织诊断：通过访谈、问卷、数据分析识别核心问题</li>
  <li>组织重构：扁平化组织架构，明确职责边界</li>
  <li>流程优化：梳理核心业务流程，去除冗余环节</li>
  <li>机制设计：建立清晰的决策机制与协作机制</li>
</ul>
<h3>项目成果</h3>
<p>决策周期缩短50%，跨部门协作效率提升30%，员工满意度显著提升。</p>'''


def _svc_case_mfg() -> str:
    return '''<h3>项目背景</h3>
<p>某传统制造企业希望借助数字化提升运营效率，但缺乏清晰路径与内部能力。</p>
<h3>解决方案</h3>
<ul>
  <li>数字化战略规划：明确愿景、目标与路径</li>
  <li>业务流程重塑：以数字化思维重新设计核心流程</li>
  <li>系统选型与实施：协助选型并陪伴实施</li>
  <li>组织能力建设：培养数字化人才与团队</li>
</ul>
<h3>项目成果</h3>
<p>生产效率提升25%，库存周转提升40%，订单交付周期缩短30%。</p>'''


def _svc_init_fragments(company: str, brand: str) -> None:
    """初始化碎片数据（服务业）。"""
    grp_contact = FragmentGroup(name='联系方式', sort_order=100)
    grp_home = FragmentGroup(name='首页内容', sort_order=90)
    db.session.add_all([grp_contact, grp_home])
    db.session.flush()

    fragments = [
        Fragment(name='客服电话', slug='contact_phone', group_id=grp_contact.id,
                 field_type='text', value='400-666-8888', sort_order=100, is_enabled=True),
        Fragment(name='客服邮箱', slug='contact_email', group_id=grp_contact.id,
                 field_type='text', value='contact@yunlan-consulting.com', sort_order=90, is_enabled=True),
        Fragment(name='公司地址', slug='contact_address', group_id=grp_contact.id,
                 field_type='textarea',
                 value='上海市浦东新区XX路XX号XX大厦X楼', sort_order=80, is_enabled=True),
        Fragment(name='ICP备案号', slug='icp', group_id=grp_contact.id,
                 field_type='text', value='沪ICP备2026000000号', sort_order=70, is_enabled=True),
        Fragment(name='微信二维码', slug='wechat_qrcode', group_id=grp_contact.id,
                 field_type='image', value='', sort_order=60, is_enabled=True),

        Fragment(name='首页公告', slug='home_notice', group_id=grp_home.id,
                 field_type='richtext',
                 value=f'<p>欢迎访问{company}官方网站！专业企业管理咨询服务商。</p>',
                 sort_order=100, is_enabled=True),
        # 首页轮播图 v2.2.0 起由 banner 插件演示钩子生成（home-hero 分组），
        # 不再写入 home_banner_* 碎片
    ]
    db.session.add_all(fragments)

