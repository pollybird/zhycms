# zhycms 升级迁移指南

> **许可证提示**：自 v3.2.7 起项目改用木兰宽松许可证第2版（Mulan PSL v2），全文见 [LICENSE](./LICENSE)。从 v3.2.6 或更早版本升级到 v3.2.7 及以后版本，即表示接受新许可证；旧版本仍按 Apache License 2.0 提供，全文见 [licenses/LICENSE-APACHE-2.0](./licenses/LICENSE-APACHE-2.0)。

本文件包含各版本升级迁移指引。**v3.3.7 → v3.4.0 无数据库迁移（仍为 `0021`）、无新增 Python 依赖（新增前端静态资产随包分发），覆盖代码 + 重启即可（前端双栈版，注意：自制主题零改动继续运行旧栈，可在站点设置强制回退，见下文）**；**v3.3.6 → v3.3.7 无数据库迁移（仍为 `0021`）、无新增运行依赖（`mypy` 仅开发依赖），覆盖代码 + 重启即可（技术债清理版，注意：**`SECRET_KEY` 长度不足 32 位或命中弱值将拒绝启动**，升级前务必先设置合规密钥，见下文）**；**v3.3.5 → v3.3.6 无数据库迁移（仍为 `0021`）、无新增依赖，覆盖代码 + 重启即可（匿名版本指纹修复 + 前台渲染脱敏版，注意：匿名 `/healthz?detail=1` 与 OpenAPI 不再暴露版本/栈指纹、`csrf.js` 不再可缓存，见下文）**；**v3.3.4 → v3.3.5 无数据库迁移（仍为 `0021`），`requirements.txt` 新增 `gmssl==3.2.2`，覆盖代码 + 装依赖 + 重启即可（国密支持与架构治理版，注意：旧部署默认国际算法、密文与签名格式不变；国密安装不可直接降级，见下文）**；**v3.3.3 → v3.3.4 有数据库迁移 `0021`（新增 `site_domains` 表 + 子域唯一索引改为普通索引，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（缺陷修复与多域名版，注意：子域 `www` 可按所属域名复用、单站可绑定多个独立域名，见下文）**；**v3.3.2 → v3.3.3 无数据库迁移（仍为 `0020`）、`requirements.txt` 无新增必需依赖，覆盖代码 + 重启即可（信创适配增量版：新增 PolarDB for PostgreSQL 15 支持，Apache 2.0 开源；使用 Docker 编排时执行 `docker compose -f docker-compose.polardb.yml up -d --build`，见下文）**；**v3.3.1 → v3.3.2 无数据库迁移（仍为 `0020`）、`requirements.txt` 无新增必需依赖，覆盖代码 + 重启即可（信创适配增量版：新增达梦 DM8 支持；达梦部署需另装 `requirements-dm.txt`；注意：达梦为商业软件，安装包与授权文件需自行从 <https://www.dameng.com/> 获取，见下文）**；**v3.3.0 → v3.3.1 无数据库迁移（仍为 `0020`）、无新增必需依赖，覆盖代码 + 重启即可（信创适配增量版：新增人大金仓 KingbaseES V9（pg 兼容模式）支持；注意：KingbaseES 为商业软件，镜像与授权文件需自行从 <https://www.kingbase.com.cn/download.html> 获取，见下文）**；**v3.2.12 → v3.3.0 无数据库迁移（仍为 `0020`）、无新增必需依赖，覆盖代码 + 重启即可（信创适配版，注意：切换 openGauss 需安装官方驱动并调整 URI，切换 openAMDC 只需改 `REDIS_URL`，见下文）**；**v3.2.11 → v3.2.12 有数据库迁移 `0020`（`webhook_subscriptions` + `webhook_events`，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（Webhook 事件订阅版，不配置订阅则零外发请求，见下文）**；**v3.2.10 → v3.2.11 无数据库结构变更、无新增依赖，覆盖代码 + 重启即可（OpenAPI 公开版，注意：写端点默认关闭，需在「全局设置 → 内容 API」开启并改用 JWT，见下文）**；**v3.2.9 → v3.2.10 无数据库结构变更、无新增依赖，覆盖代码 + 重启即可（多进程 / 多实例版，注意：多 worker / 多实例必须配置 `REDIS_URL`，见下文）**；**v3.2.8 → v3.2.9 有数据库迁移 `0019`（会员短信验证码 `fail_count`，未安装会员插件时自动跳过），无新增依赖，覆盖代码 + 执行迁移 + 重启即可（安全修复版，注意：存量短信验证码需重新获取、内容 API 不再输出会员专属栏目、后台退出仅接受 POST，见下文）**；**v3.2.7 → v3.2.8 有数据库迁移 `0018`（`site_jobs` + `site_recycle_bin`，自动执行可降级），Docker 默认 Redis 镜像升级到 `redis:8-alpine`，覆盖代码 + 重启即可（站群运维平台化版，注意：站点删除改为回收站、证书检查只告警不续签，见下文）**；**v3.2.6 → v3.2.7 有数据库迁移 `0017`（`site_metric_snapshots` + 索引，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（站群部署与可观测版，单站点无需改动 nginx，见下文）**；**v3.2.5 → v3.2.6 有数据库迁移 `0016`（`login_logs.site_id`，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（站点级设置与日志可见性版，注意：存量登录日志仅超管可见、站点级配置未设置时回退默认站点，见下文）**；**v3.2.4 → v3.2.5 无数据库结构变更、无新增依赖，覆盖代码 + 重启即可（后台菜单分类版，原「系统设置」拆分为「站点设置」与「全局设置」，见下文）**；**v3.2.3 → v3.2.4 无数据库结构变更、无新增依赖，覆盖代码 + 重启即可（密码策略可配置版，默认严格策略不变，可在「全局设置 → 后台安全」放宽，见下文）**；**v3.2.2 → v3.2.3 有数据库迁移 `0015`（`user_roles.site_id` + 唯一约束站点化，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（角色体系站点化版，注意：存量全局角色保持全站语义，新分配请按站点授权，见下文）**；**v3.2.1 → v3.2.2 有数据库迁移 `0014`（教程/页面构建/上传索引/第三方绑定补 `site_id` 并站点化唯一约束，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（站群内容隔离补全版，注意：新上传文件路径增加 `site{N}` 前缀，历史文件不受影响，见下文）**；**v3.2.0 → v3.2.1 有数据库迁移 `0013`（`sites.subdomain` 唯一索引，自动执行），无新增依赖，覆盖代码 + 重启即可（站群缺陷修复版，注意：站点权限仅在账号做过站点绑定后生效，见下文）**；**v3.1.10 → v3.2.0 有数据库迁移 `0012`（站点注册表 + 内容表 `site_id` 维度列，自动执行可降级），无新增依赖，覆盖代码 + 重启即可（站群版，注意：单站点部署零感知、默认站点 `site_id=0`，见下文）**；**v3.1.9 → v3.1.10 无数据库结构变更、无新增依赖，覆盖代码重启即可（纵深防御与合规加固专项，注意：后台新密码需 12 位四类字符、CORS 新值拒 `*`、加密密钥不可用时后台全页红色横幅告警，见下文）**；**v3.1.8 → v3.1.9 无数据库结构变更、无新增依赖，覆盖代码重启即可（安全修复专项，注意：production 下 DEBUG=True 将拒绝启动、登录会清空登录前 Session、配置 `REDIS_URL` 时 JWT 登出即时失效，见下文）**；**v3.1.7 → v3.1.8 无数据库结构变更、无新增依赖，覆盖代码重启即可（安全加固专项，注意：插件包直传默认关闭、敏感凭证自动加密入库需备份 `instance/enc_key`，见下文）**；**v3.1.6 → v3.1.7 无数据库结构变更、无新增依赖，覆盖代码重启即可（修复批量操作 403、搜索索引重建超时、数据库迁移 1000+ 行失败）**；**v3.1.5 → v3.1.6 无数据库结构变更、无新增依赖，覆盖代码重启即可（异常吞噬专项治理，仅异常类型收窄与日志留痕补充，行为零变更）**；**v3.1.4 → v3.1.5 有数据库结构变更（迁移 `0011`，5 张表各新增 `*_md`/`*_format` 两列，自动执行），新增 1 个 Python 依赖 `markdown`，覆盖代码 + 装依赖 + 重启即可；升级后默认仍为 CKEditor，老用户完全无感**；**v3.1.3 → v3.1.4 全文搜索引擎切换为 Tantivy + pkuseg 中文分词，需更新依赖；有数据迁移 `0010`（搜索引擎标识自动切换），无数据库结构变更；升级后首次启动自动后台重建索引（注意：pkuseg 模型首次初始化需联网下载约 60MB，离线部署见下文预置方法）**；**v3.1.2 → v3.1.3 无数据库结构变更、无新增依赖，覆盖代码重启即可（注意：浏览量统计改为缓存累加+周期合并的近似值语义，见下文）**；**v3.1.1 → v3.1.2 无数据库结构变更、无新增依赖，覆盖代码重启即可（注意：若曾上传 SVG 作为 LOGO 需到「上传安全」打开 SVG 开关，见下文）**；**v3.1.0 → v3.1.1 无数据库结构变更、无新增依赖，覆盖代码重启即可（注意：内容 API 升级后强制要求令牌，见下文）**；**v3.0.x → v3.1.0 无数据库结构变更、无新增依赖，覆盖代码重启即可（数据库迁移插件默认不启用，需用请在「插件管理」中手动开启）**；**v2.6.x → v3.0.0 需执行迁移 `0009`（页面构建器两张表），无新增依赖**；**v2.6.3 → v2.6.4 需执行迁移 `0008`（columns.member_only），无新增依赖**；**v2.6.2 → v2.6.3 无破坏性变更，覆盖代码 + 装依赖即可**；**v2.6.1 → v2.6.2 无破坏性变更，覆盖代码重启即可**；**v2.6.0 → v2.6.1 无破坏性变更，覆盖代码重启即可**；**v2.5.2 → v2.6.0 无破坏性变更，覆盖代码重启即可**；**v2.5.x → v2.5.2 自动迁移 `0007`**；**v2.4.x → v2.5.0 执行 Alembic 迁移 0005+0006 建翻译表，覆盖代码 + 装依赖即可**；运行 v1.1（及更早 1.x）版本的站点升级到 v2.0 涉及大量结构变更，请完整阅读本文后半部分后再操作。

---

## v3.3.7 → v3.4.0 升级（2026-12-26）

v3.4.0 是**前端技术栈升级版**：后台与 8 套官方主题迁移到 Bootstrap 5.3 +
jQuery 4.1（后台 AdminLTE 4.10.5），用户自制主题默认继续运行
Bootstrap 4.6.2 + jQuery 3.6.4。
**核心无数据库迁移（仍为 `0021`），无新增 Python 依赖**；新增的前端库均为
仓库内静态文件，不引入 npm / 构建链。新增内置插件 `admin_sms_2fa`（后台短信
验证）默认不启用，启用时自动创建两张插件表，不影响核心迁移版本。

### 一、升级步骤

1. 备份数据库与 `instance/` 目录（本次无迁移，备份用于回滚兜底）。
2. 覆盖代码并重启应用；**无需执行数据库迁移，无需安装新依赖**。
3. 打开任意前台页面与后台页面，确认静态资源无 404（浏览器控制台）。
4. 登录后台确认版本显示 `v3.4.0`。

> 升级后首次访问会因 `?v=3.4.0` 重新拉取 CSS/JS，无需手动清浏览器缓存；
> 服务端页面缓存键已纳入栈标识，切换栈设置会自动失效。

### 二、升级后的行为变化

| 站点使用的主题 | 自动运行栈 | 需要做什么 |
|---|---|---|
| 8 套官方主题（default/blue/manufacturing/…） | modern：Bootstrap 5.3 + jQuery 4.1 | 无 |
| 自制/第三方主题（manifest 无 `assets`） | legacy：Bootstrap 4.6 + jQuery 3.6 | 无，零改动继续运行 |
| 自制主题已声明 `"assets": {"ui": "bs5"}` | modern（需已完成迁移） | 无 |
| 站点设置显式 `legacy` 或 `modern` | 以站点设置为准 | 仅灰度/排障时使用 |

后台不受上述设置影响，升级后固定 modern（AdminLTE 4 + Bootstrap 5）。

### 三、紧急回退（自制主题出现样式/交互异常时）

后台「站点设置 → 网站设置 → 前台前端栈」选择 **强制 Bootstrap 4 旧栈**，
保存后前台立即回到 v3.3.x 的渲染与交互，无需回滚代码。
排查完成后再切回 `auto`。

### 四、自制主题升级到 Bootstrap 5（可选）

不升级不影响使用；需要升级时：

1. 运行检测工具，确认当前残留：

   ```bash
   python scripts/check_theme_compat.py --theme <你的主题 slug>
   ```

2. 按 [主题模板开发 API](docs/THEME_TEMPLATE_API.md) §2.1 迁移标记
   （`data-bs-*`、`form-select`、`text-bg-*`、`ms/me-*`、`text-end` 等），
   `base.html` 改用 `{{ ui_assets('frontend') }}` 加载公共库。
3. 在 `manifest.json` 增加 `"assets": {"ui": "bs5"}` 并把 `version` 提升一个主版本。
4. 重新上传/启用主题，回归首页、列表、详情、搜索、404 五类页面。

### 五、jQuery 4 与自定义脚本

- modern 页面加载 jQuery 4.1.0 + `jquery-migrate 4.0.2` + `compat/jquery-legacy.js`，
  绝大多数 3.x 写法可继续运行，控制台会给出弃用告警。
- 若主题/插件脚本依赖已彻底移除的 API 且告警较多，可暂时把站点切到 legacy 栈，
  待脚本改造完成后再切回。
- 后台固定 modern；自定义后台脚本请改用 `bootstrap.*` 原生 API。

### 六、插件与构建器

- 11 个内置插件（analytics / auto_translate / banner / db_migrator / form /
  friend_link / member / oss_storage / product / recruit / tutorial）版本升 **2.0.0**，
  模板契约变更（前台模板按栈输出）；覆盖代码即生效，无需重装插件。
- 新增内置插件 `admin_sms_2fa`（后台短信验证，默认不启用）：启用并在后台
  「后台短信验证」页为管理员绑定手机号后，密码校验通过还需短信验证码；支持
  日志 / 阿里云 / 通用 HTTP 通道，以及未绑定手机号账号「跳过验证 / 禁止登录」策略。
  插件启用时自动创建 `admin_sms_2fa_bindings` / `admin_sms_2fa_codes` 两张表，
  核心迁移版本不变；不启用时对现有登录流程零影响。
- 页面构建器：已发布内容无需重新保存，渲染壳自动包裹 `.zhycms-user-content`；
  轮播组件在 modern 下使用 BS5 原生属性，历史布局 JSON 不需要转换。

### 七、回滚

- 优先用「前台前端栈 = legacy」做功能回退（不动数据库与代码）。
- 需要整体回滚时直接覆盖回 v3.3.7 代码并重启；本次无迁移，数据库无需处理。

## v3.3.6 → v3.3.7 升级（2026-12-19）

v3.3.7 是**技术债清理版**：SQLAlchemy 2.0 遗留 API（`Query.get()`）全量迁移、
`SECRET_KEY` 强度校验、类型注解体系与 mypy 门禁。
**无数据库迁移（仍为 `0021`），无新增运行依赖。**
> 注意：本次升级**可能拒绝启动**，升级前请先按「二、升级前必做：检查 SECRET_KEY」。

### 一、升级步骤

1. 备份数据库与 `instance/` 目录。
2. **检查并设置 `SECRET_KEY`**（见下节）；容器部署还需确认编排中已设置 `SECRET_KEY`。
3. 覆盖代码并重启应用；**无需执行数据库迁移，无需新增运行依赖**。
4. 登录后台确认版本显示 `v3.3.7`；启动日志中不应出现 `SECRET_KEY 强度校验未通过`。

### 二、升级前必做：检查 SECRET_KEY

v3.3.7 起启动时强制校验会话密钥强度：长度 ≥32 位、不命中常见弱值
（`changeme`、`your-secret`、测试固定值等）、唯一字符数 ≥10。

| 当前密钥来源 | 不合格时的行为 |
|---|---|
| 环境变量 `ZHYCMS_SECRET_KEY`（含旧前缀 `ZHOCMS_SECRET_KEY`） | **拒绝启动**，报错含生成命令 |
| `instance/secret_key` 文件（未设环境变量时） | 自动重新生成并告警，**所有登录会话失效** |
| 首次启动自动生成 | 天然合格（64 位十六进制） |

生成合规密钥：

```bash
python -c "import secrets; print(secrets.token_hex(32))"
# 或
openssl rand -hex 32
```

设置后重启生效。若使用 Docker 编排，`docker-compose*.yml` 已将 `SECRET_KEY` 改为必填
（原先默认 `changeme`），未在 `.env` 或 shell 中设置会直接报错退出。

### 三、兼容性说明

- **`Query.get()` → `db.session.get()`**：纯等价替换（同样走 identity map，不产生额外 SQL），
  业务行为、路由、endpoint 均不变。
- **类型注解**：全部为静态注解，运行时行为不变；插件无需改动。
- **CI 门禁**：pytest 增加 `-W error::sqlalchemy.exc.LegacyAPIWarning`，
  仅影响本仓库开发与 CI，不影响已部署实例。
- 若仍在使用 `changeme` 之类的历史密钥，请按上节轮换；轮换后旧会话全部失效，属预期行为。

---

## v3.3.5 → v3.3.6 升级（2026-12-13）

v3.3.6 是**匿名版本指纹修复 + 前台渲染脱敏版**：`/api/v1/openapi.json` 与 `/healthz?detail=1`
不再对匿名请求回显 CMS 精确版本与栈指纹；meta 标签不再输出字面量 "None"；robots.txt 不再原文
暴露自定义后台前缀；`csrf.js` 改为动态输出消除静态指纹。同时完成第二批热点文件拆分
（`search.py` / `sites.py` / `frontend/views.py` 拆为包）。
**无数据库迁移（仍为 `0021`），无新增依赖。**

### 一、升级步骤

1. 备份数据库与 `instance/` 目录。
2. 覆盖代码并重启应用；**无需执行数据库迁移，无需新增依赖**。
3. 登录后台确认版本显示 `v3.3.6`。

### 二、兼容性说明（旧部署零改动）

- 路由、endpoint、`url_for` 与导入路径不变：热点文件拆分为包后，
  `from app.utils.search import ...`、`from app.frontend.views import ...`、
  `from app.admin.system.sites import ...` 等既有导入继续可用，插件与主题无需改动。
- **匿名 `/healthz?detail=1` 行为变更**：匿名请求只返回 `status` / `database` /
  `detail: restricted`，不再下发 `cms_version`、`db_dialect`、缓存/限流/调度器实现与站点 ID。
  若运维脚本依赖这些字段，配置 `ZHYCMS_HEALTH_TOKEN` 并在请求头带 `X-Health-Token` 即可恢复
  （后台登录态或 `ZHYCMS_HEALTH_DETAIL_PUBLIC=true` 也可放开）。轻量 `/healthz` 探活语义不变，
  Docker `HEALTHCHECK` 不受影响。
- **`/api/v1/openapi.json` 的 `info.version`** 从发布号改为独立契约版本 `1.0.0`，
  依赖该字段判断版本的调用方需改用其他方式（契约形状本身未变）。
- **`csrf.js` 不再可缓存**：响应头 `Cache-Control: no-store`，每次回源取新噪点。
  单文件约 2 KB，对页面加载影响可忽略；若前置 CDN 强制缓存该路径，需按 `Cache-Control`
  透传或加入例外，否则同一访客会看到固定散列。
- SEO 行为仅影响空值场景（`None` → 空串），非空值逐字符不变；robots.txt 仅在自定义后台前缀时
  变化（首尾字母 + 通配符），默认前缀 `admin` 与 ≤3 位前缀输出与之前完全一致。

### 三、回退

直接回退到 v3.3.5 代码 + 重启即可；无数据库迁移、无新增依赖、无数据格式变化。

---

## v3.3.4 → v3.3.5 升级（2026-11-29）

v3.3.5 是**国密支持与架构治理版**：敏感配置、密码哈希、Webhook / JWT / 会话签名支持国密算法；
拆分 `app/__init__.py` 与 `app/utils/bootstrap.py`；初始化向导重构为 4 步；新增架构文档与校验脚本。
**无数据库迁移（仍为 `0021`），`requirements.txt` 新增 `gmssl==3.2.2`。**

### 一、升级步骤

1. 备份数据库与 `instance/` 目录（至少 `instance/enc_key`；国密站点还需 `instance/crypto_profile.json`）。
2. 安装依赖：`pip install -r requirements.txt`（新增 `gmssl`）。
3. 覆盖代码并重启应用；**无需执行数据库迁移**。
4. 登录后台确认版本显示 `v3.3.5`；访问 `/setup` 应自动跳转登录（已初始化站点不会进入向导）。

### 二、兼容性说明（旧部署零改动）

- 未显式选择国密的存量安装不写 `instance/crypto_profile.json`，运行时按 `intl` 处理；
  对称密文（`gAAAAA...`）、密码哈希（scrypt）、JWT `HS256`、Webhook `HMAC-SHA256`、会话签名格式均与 v3.3.4 一致；
- 非安全用途摘要（缓存键、上传去重、ETag）保持 SHA-256，缓存不失效；
- 文件拆分后 `from app import create_app`、`from app.utils.bootstrap import ...`、`admin_url_for` 等导入路径不变，插件/主题无需改动；
- `gmssl` 为可选能力依赖：不安装也能正常运行国际算法站点，只是初始化向导会禁用「国密算法」选项。

### 三、初始化向导变化

- 新装入口仍为 `/setup`，流程变为 4 步（环境检测 → 数据库 → 安全与管理员 → 演示数据）；
- 已安装站点访问 `/setup` 会直接跳转登录，不受影响；
- 数据库连接支持「测试连接」；安装状态保存在 `instance/.setup_state.json`（权限 600），成功后删除并写 `instance/.installed`；
- 国密选择仅在安装时生效，安装后不可更改。

### 四、回退

- 国际算法（默认）：直接回退到 v3.3.4 代码 + 重启即可，密文与签名可读；
- 国密算法：旧版本无法解密 `gm1:` 密文，**不支持直接回退**；如需回到国际算法需重新安装或等待后续重加密工具；
- 回退前务必备份数据库与 `instance/`。

---

## v3.3.3 → v3.3.4 升级（2026-11-28）

v3.3.4 是**缺陷修复与站群增强版**：修复文章保存超时（Redis 全量清缓存）与子域标签重复误报，新增单站点多独立域名。**有数据库迁移 `0021`，`requirements.txt` 无新增依赖**。

### 一、升级步骤

1. 覆盖代码并重启应用；启动时自动执行迁移 `0021`（也可手动 `flask db upgrade`）。
2. 迁移内容：
   - 新建 `site_domains` 表（附加域名，`domain` 唯一、`site_id` 级联删除）；
   - `sites.subdomain` 的 `ix_sites_subdomain` 由唯一索引改为普通索引；存量数据不变。
3. 无需重建缓存或改配置；升级后文章保存不再全量清理 Redis 缓存，仅按站点前缀 `SCAN` + 批量 `DEL`。

### 二、行为变化

- **子域不再全局唯一**：站点 A(a.com, `www`) 与站点 B(b.com, `www`) 可同时存在，`www.a.com` / `www.b.com` 分别解析；仅当两个站点都没有独立域名（纯泛解析）时仍要求子域标签唯一。
- **解析优先级**：精确域名（主域/附加域）→ 域名作用域子域 → 全站唯一子域回落 → 默认站点。
- **多域名**：站点表单新增“附加域名”（每行一个，最多 10 个）；`sites.domain` 仍是主域名，跨站 URL、证书检查以主域名为准。
- **缓存键**：前台整页缓存不再拼接随机查询参数（仅保留 `page`），升级后旧键会在 TTL 内自然过期或随站点内容变更被清理。

### 三、回退

- 回退代码前建议先 `flask db downgrade 0020`：会删除 `site_domains` 表并恢复子域唯一索引；若已存在重复子域，降级会中止并列出冲突，需先清理。

## v3.3.2 → v3.3.3 升级（2026-11-28）

v3.3.3 是**信创适配增量版**：新增 **PolarDB for PostgreSQL 15** 数据库支持。**无数据库迁移、`requirements.txt` 无新增必需依赖**（迁移仍为 `0020`），MySQL / PostgreSQL / openGauss / KingbaseES / 达梦 / Redis 部署行为不变。

> PolarDB for PostgreSQL 源码遵循 Apache License 2.0，官方镜像可自由拉取与分发；本仓库新增 `docker-compose.polardb.yml`，镜像为 `polardb/polardb_pg_binary:15`。

### 一、存量部署

1. 覆盖代码并重启应用，无需执行 `flask db upgrade`。
2. 现有数据库不受影响；如未使用 PolarDB，可忽略本版本。

### 二、切换/PolarDB 新装（可选）

1. **Docker 编排（推荐）**：`cp docker/.env.example .env`，修改 `SECRET_KEY` 与 `POLARDB_PASSWORD`，执行 `docker compose -f docker-compose.polardb.yml up -d --build`。
2. **外部 PolarDB-PG**：按 [docs/DEPLOY_POLARDB.md](docs/DEPLOY_POLARDB.md) 初始化实例，创建应用账号与数据库（账号需为库 owner），并将 `ZHYCMS_DB_URI` 设为 `polardb_pg+psycopg2://用户:密码@主机:5432/zhycms`。
3. 初始化向导中可选择「PolarDB for PostgreSQL」（默认端口 5432）。
4. 首次启动自动建表并补齐迁移版本（全新库 stamp `0020`）；`/healthz?detail=1` 应返回 `db_dialect=polardb_pg`。
5. 备份/恢复使用 `pg_dump` / `psql`（应用镜像 `pollybird/zhycms:polardb` 已内置 `postgresql-client`）；裸机部署可通过 `ZHYCMS_POLARDB_BIN` 指向 PolarDB 的 `bin` 目录。客户端主版本需与服务端一致（15）。

> 限制：仅支持 PolarDB for PostgreSQL 单机文件系统部署；PolarDB-X、云上集群版管理接口未适配。详见 [docs/DEPLOY_POLARDB.md](docs/DEPLOY_POLARDB.md)。
>
> **信创编排默认缓存**：`docker-compose.opengauss.yml` / `docker-compose.kingbase.yml` / `docker-compose.polardb.yml` 默认启动 openAMDC 并设置 `REDIS_URL=redis://openamdc:6379/0`；如需继续使用 Redis，追加 `--profile redis` 并显式覆盖 `REDIS_URL=redis://redis:6379/0`。
>
> **信创适配阶段性收尾**：v3.3.3 后官方不再新增信创数据库适配计划，**GBase 系列（8a / 8c / 8s）官方不再计划适配**。如需自行适配，可参照 openGauss / KingbaseES / 达梦 DM8 / PolarDB 的代码、测试与部署文档，详见 [docs/XINCHUANG_ADAPTATION.md](docs/XINCHUANG_ADAPTATION.md)。

## v3.3.1 → v3.3.2 升级（2026-11-27）

v3.3.2 是**信创适配增量版**：新增**达梦 DM8** 数据库支持。**无数据库迁移、`requirements.txt` 无新增必需依赖**（迁移仍为 `0020`），MySQL / PostgreSQL / openGauss / KingbaseES / Redis 部署行为不变。

> **授权声明**：本项目仅实现对达梦 DM8 的适配支持。达梦 DM8 为商业软件，其安装包、
> 客户端工具与授权文件（license）需用户自行到 <https://www.dameng.com/> 下载并获取
> 官方授权；本仓库不分发其二进制或许可证。

### 一、升级步骤

```bash
cp .env .env.bak    # 如使用 .env
git pull
python run.py       # 或重启 gunicorn / 容器
```

无需执行 `flask db upgrade`。

### 二、切换到达梦 DM8（可选）

1. 从达梦官方获取并安装 DM8 实例与授权（本仓库不提供镜像或安装包）。
2. 安装驱动：`pip install -r requirements-dm.txt`。
3. 创建应用账号与同名 Schema，并授予 DBA（示例见 [docs/DEPLOY_DM.md](docs/DEPLOY_DM.md)）。
4. 将 `ZHYCMS_DB_URI` 设为 `dm+dmPython://用户:密码@主机:5236/Schema`，或在初始化向导中选择「达梦 DM8」（默认端口 5236）。
5. 首次启动自动建表并补齐迁移版本（全新库 stamp `0020`，旧库增量升级至 `0020`）；`/healthz?detail=1` 应返回 `db_dialect=dm`。
6. 备份/恢复改用 `dexp` / `dimp`，工具目录通过 `ZHYCMS_DM_BIN` 指定（可指向 `bin` 目录或 `DM_HOME`）；如工具报动态库缺失，需把达梦客户端 `bin` 目录加入运行应用进程的 `LD_LIBRARY_PATH`。

> 限制：x86_64 与 aarch64（鲲鹏）均已验证；Schema 即「数据库名」；未安装 `dexp` / `dimp` 时仅后台备份/恢复不可用。详见 [docs/DEPLOY_DM.md](docs/DEPLOY_DM.md) 与 [docs/DM8_ARM_TEST_REPORT.md](docs/DM8_ARM_TEST_REPORT.md)。

### 三、回退

改回原数据库 `ZHYCMS_DB_URI` 后重启即可，无结构变更。

---

## v3.3.0 → v3.3.1 升级（2026-11-26）

v3.3.1 是**信创适配增量版**：新增人大金仓 **KingbaseES V9（pg 兼容模式）** 数据库支持。**无数据库迁移、无新增必需 Python 依赖**（迁移仍为 `0020`，`requirements.txt` 不变），MySQL / PostgreSQL / openGauss / Redis 部署行为不变。

> **授权声明**：本项目仅实现对 KingbaseES 的适配支持。KingbaseES 为商业软件，其 Docker
> 镜像、客户端工具与授权文件（license）需用户自行到
> <https://www.kingbase.com.cn/download.html> 下载并获取官方授权；本仓库不分发其二进制或许可证。

### 一、升级步骤

```bash
# 1. 备份代码、配置与数据库
cp .env .env.bak    # 如使用 .env

# 2. 更新代码到 v3.3.1
git pull

# 3. 重启服务
python run.py       # 或重启 gunicorn / 容器
```

无需执行 `flask db upgrade`。

### 二、切换到 KingbaseES（可选，pg 兼容模式）

1. 从官方获取并加载 KingbaseES V9 镜像（`docker load -i KingbaseES_V009R001C010B0004_x86_64_Docker.tar`），或使用自有镜像仓库地址（在 `.env` 设置 `KINGBASE_IMAGE`）。
2. 使用编排：`docker compose -f docker-compose.kingbase.yml up -d`；或把 `ZHYCMS_DB_URI` 改为 `kingbase+psycopg2://system:密码@主机:54321/库名`，并在初始化向导中选择「KingbaseES（信创推荐）」。
3. 首次启动自动执行迁移至 `0020`；`/healthz?detail=1` 应返回 `db_dialect=kingbase`。
4. 备份恢复改用 `sys_dump` / `ksql`：客户端工具目录通过 `ZHYCMS_KINGBASE_BIN` 指定，`LD_LIBRARY_PATH` 指向其 `lib`（compose 已自动挂载），密码经 `KINGBASE_PASSWORD` 环境变量注入（ksql / sys_dump 不识别 `PGPASSWORD`）。

> 限制：仅支持 `DB_MODE=pg`；oracle / mysql / sqlserver 兼容模式、V8 系列暂未验证。x86_64 与 aarch64（鲲鹏）双架构均已端到端实测通过。连接与迁移复用标准 `psycopg2-binary`，无需专用驱动；但备份/恢复的客户端工具需用户自行提供。详见 [docs/DEPLOY_KINGBASE.md](docs/DEPLOY_KINGBASE.md)。

### 三、回退

改回原数据库 `ZHYCMS_DB_URI` 后重启即可，无结构变更。

---

## v3.2.12 → v3.3.0 升级（2026-11-22）

v3.3.0 是**信创适配版**：新增 openGauss 7.0 数据库与 openAMDC 1.0.0 缓存后端支持。**无数据库迁移、无新增必需 Python 依赖**，MySQL / PostgreSQL / Redis 部署行为不变。

### 一、升级步骤

```bash
# 1. 备份代码、配置与数据库
cp .env .env.bak    # 如使用 .env

# 2. 更新代码到 v3.3.0
git pull

# 3. 重启服务
python run.py       # 或重启 gunicorn / 容器
```

无需执行 `flask db upgrade`。

### 二、切换到 openGauss（可选）

1. 安装 openGauss 官方 psycopg2 驱动并设置 `LD_LIBRARY_PATH`，或直接使用 `pollybird/zhycms:opengauss` 镜像；驱动地址与已知问题见 [docs/DEPLOY_OPENGAUSS.md](docs/DEPLOY_OPENGAUSS.md)。
2. 把 `ZHYCMS_DB_URI` 改为 `opengauss+psycopg2://用户:密码@主机:5432/库名`，或在初始化向导中选择「openGauss（信创推荐）」。
3. 首次启动自动执行迁移至 `0020`；`/healthz?detail=1` 应返回 `db_dialect=opengauss`。
4. 备份恢复改用 `gs_dump` / `gsql`，可通过 `OPENGAUSS_BIN` 或 `ZHYCMS_DB_DUMP_BIN_DIR` 指定工具目录。

> 限制：本次仅验证 openGauss 7.0 x86_64；aarch64 驱动未验证；官方 SQLAlchemy 方言为可选增强，未实测。

### 三、切换到 openAMDC（可选）

1. 启动 openAMDC 容器：`docker compose --profile openamdc up -d`（或自行部署 `pollybird/openamdc:1.0.0`）。
2. 把 `REDIS_URL` 改为 `redis://openamdc:6379/0` 后重启应用。
3. `/healthz?detail=1` 应返回 `redis_flavor=openamdc`；后台 Redis 页显示 `openAMDC 1.0.0`。

> 镜像默认关闭 RDB/AOF，重启后服务端 Session 失效属预期；Sentinel 自动切换、Cluster 与 TLS 未验证，详见 [docs/DEPLOY_OPENAMDC.md](docs/DEPLOY_OPENAMDC.md)。

### 四、回退

- 数据库：把 `ZHYCMS_DB_URI` 改回原 MySQL/PostgreSQL 连接串，重启即可（无结构变更）。
- 缓存：把 `REDIS_URL` 改回原 Redis 地址，或留空回退 SimpleCache。
- 代码：按既有方式回退到 v3.2.12；数据库中 `alembic_version` 仍为 `0020`，无需降级。

### 五、行为变化

1. `/healthz?detail=1` 新增 `db_dialect` 与 `redis_flavor` 字段；默认 `/healthz` 不变。
2. 缓存键前缀由 `zhycms:` 改为 `zhycms:cache:`，修复清缓存误删会话的问题；升级后旧缓存自然过期，无需手工清理。
3. 未配置 `REDIS_URL` 时仍使用 SimpleCache，行为与 v3.2.12 一致。

## v3.2.11 → v3.2.12 升级（2026-11-21）

v3.2.12 是**Webhook 事件订阅版**：新增订阅与投递记录两张表（迁移 `0020`），业务事件可签名外送。无新增 Python 依赖。

### 一、升级步骤

```bash
# 1. 备份代码与配置
cp .env .env.bak    # 如使用 .env

# 2. 更新代码到 v3.2.12
git pull

# 3. 重启服务（启动时自动执行迁移 0020）
python run.py       # 或重启 gunicorn / 容器
```

迁移也可手动执行：`flask db upgrade`；降级 `flask db downgrade` 会删除两张 webhook 表。

### 二、行为变化

1. **默认零外发**：不配置订阅时系统行为与 v3.2.11 完全一致；在「全局设置 → Webhook 集成」（`site:manage`）新增订阅后才开始外送事件。
2. **接收地址限制**：默认仅允许 HTTPS 公网地址，内网地址保存与发送均被拒绝；确需 HTTP 或内网地址时分别设置 `webhook_allow_http=on`、`webhook_allow_private=on`（数据库设置键，建议仅内网测试环境使用）。
3. **投递节奏**：内置调度器每 10 秒投递一轮；多 worker 下仅领导者进程执行。外置调度时改用 cron 调用 `python -m app.services.webhook --once`。
4. **密钥管理**：签名密钥仅在创建/轮换时完整显示一次，数据库为 Fernet 密文；轮换后旧密钥立即失效，请及时同步到接收方。
5. **接收方要求**：按 `X-ZhyCMS-Signature` 校验 HMAC-SHA256 签名（建议时间戳偏差 ≤ 5 分钟），按 `X-ZhyCMS-Delivery` 幂等；详见 [docs/WEBHOOK.md](docs/WEBHOOK.md)。

## v3.2.10 → v3.2.11 升级（2026-11-21）

v3.2.11 是**OpenAPI 公开版**：内容 API 提供 OpenAPI 3.0 契约与写端点，并附带官方 Python SDK。**无数据库迁移、无新增 Python 依赖**。

### 一、升级步骤

```bash
# 1. 备份代码与配置
cp .env .env.bak    # 如使用 .env

# 2. 更新代码到 v3.2.11
git pull

# 3. 重启服务
python run.py       # 或重启 gunicorn / 容器
```

无需执行 `flask db upgrade`。

### 二、行为变化

1. **写端点默认关闭**：`api_write_enable` 默认为 `off`，此时所有 `POST/PUT/DELETE` 内容接口返回 404，存量只读 API 不受影响。需要写入时在「全局设置 → 内容 API」开启。
2. **写接口仅接受 JWT**：开启后 `X-API-Token` 静态令牌不能调用写接口，必须先通过 `POST /api/v1/auth/login` 获取 Bearer Token。写请求按账号 + IP 限流（`api_rate_limit_write`，默认 30 次/分钟）。
3. **新增只读端点**：表单提交分页、站点列表与站点计量分别要求 `form:view` 与超级管理员，使用 JWT 或静态令牌均可读取。
4. **契约文件**：`GET /api/v1/openapi.json` 免鉴权输出当前契约；`docs/openapi.yaml` 可用 `python scripts/generate_openapi.py` 重新生成，`python scripts/check_openapi.py` 验证路由覆盖。
5. **SDK 可选安装**：`pip install ./sdk` 安装 `zhycms-sdk`，不影响主程序依赖。

## v3.2.9 → v3.2.10 升级（2026-11-21）

v3.2.10 是**多进程 / 多实例版**：限流切换 Redis 共享存储，调度器通过 Redis 领导者锁单实例执行，定时任务可外置，多实例 nginx upstream 与健康检查详情。**无数据库迁移、无新增 Python 依赖**。

### 一、升级步骤

```bash
# 1. 备份代码与配置
cp .env .env.bak    # 如使用 .env

# 2. 更新代码到 v3.2.10
git pull

# 3. 重启服务
python run.py       # 或重启 gunicorn / 容器
```

无需执行 `flask db upgrade`。

### 二、行为变化

1. **多 worker / 多实例必须配置 Redis**：未配置 `REDIS_URL` 时应用仍可启动，但限流、缓存与调度锁为进程内语义，后台会显示红色告警，定时任务可能重复执行。可设置 `ZHYCMS_REQUIRE_REDIS=1` 强制拒绝无 Redis 启动。
2. **定时任务单实例**：多 worker + Redis 时只有一个进程执行定时任务，日志中可见 `scheduler role=leader|follower`；`/healthz?detail=1` 可查看当前角色。
3. **可外置调度**：设置 `ZHYCMS_SCHEDULER_ENABLED=0` 关闭内置调度，改用系统 cron 调用对应命令；专用调度进程可设 `=1`。
4. **多实例 nginx**：`generate_nginx_sites.py` 新增 `--upstreams 127.0.0.1:5000,127.0.0.1:5001`，会生成独立的 `00-zhycms-upstream.conf`，原有 `--upstream` 用法不变。
5. **健康检查**：`/healthz` 默认行为不变；`/healthz?detail=1` 额外返回 Redis、缓存、限流、调度器角色与站点解析结果，不含敏感配置。

## v3.2.8 → v3.2.9 升级（2026-11-20）

v3.2.9 是**安全修复版**：API 登录与令牌复核账号状态，内容 API 隔离会员专属栏目，短信验证码增加防爆破与限流，SVG 上传改为白名单净化，后台退出登录仅接受 POST。**有数据库迁移 `0019`，无新增 Python 依赖**。

### 一、升级步骤

```bash
# 1. 停服并备份数据库
cp instance/zhycms.db instance/zhycms.db.bak   # 路径以实际配置为准

# 2. 更新代码到 v3.2.9
git pull    # 或下载 v3.2.9 发布包覆盖

# 3. 执行数据库迁移
flask db upgrade

# 4. 启动服务
python run.py
```

迁移 `0019` 仅给已存在的 `member_sms_codes` 表补充 `fail_count`；未安装会员插件时自动跳过，新装库由模型直接建表。

### 二、行为变化与兼容性

1. **API 账号状态即时生效**：禁用、删除或锁定的后台账号不能再登录，已签发的访问令牌与刷新令牌也会立即失效。密码连续错误会触发与后台一致的临时锁定。
2. **会员专属内容不再走内容 API**：`member_only` 栏目及其文章在栏目列表、站点导航、栏目详情、文章列表和文章详情中统一返回不存在；如需会员阅读，请使用前台会员登录流程。
3. **短信验证码需重新获取**：验证码哈希改为服务端密钥 HMAC，升级前签发且仍未过期的验证码无法继续校验，重新发送即可。连续输错默认 5 次后验证码作废；短信登录、找回密码和发送验证码接口按手机号与 IP 组合限流。
4. **SVG 上传会先净化**：开启 SVG 上传后，脚本、事件、外部链接与资源引用会被移除，仅保留白名单内的静态绘图元素和属性；包含 DTD/实体声明的 SVG 直接拒绝。
5. **后台退出改为 POST**：默认后台模板已同步；如使用自定义后台模板，请将退出链接改为带 `_csrf_token` 的 POST 表单。
6. **MySQL / PostgreSQL 迁移链修复**：此前因 MySQL 保留字 `key` 未引用（0012）或反引号写法（0003 起）导致迁移中断、版本停留在 0001/0011 的库，升级后重新启动会自动继续执行至 `0019`；如仍失败，请查看日志中的 ERROR 并按后台顶部「数据库迁移未完成」横幅提示手动执行 `flask db upgrade`。

---

## v3.2.7 → v3.2.8 升级（2026-11-18）

v3.2.8 是**站群运维平台化版**：站点克隆、证书到期巡检、站点级 ZIP 备份、批量操作与回收站，以及 Docker Redis 8 镜像升级。**有数据库迁移 `0018`，无新增 Python 依赖**。

### 一、升级步骤

```bash
# 1. 停服并备份数据库
cp instance/zhycms.db instance/zhycms.db.bak   # 路径以实际配置为准

# 2. 更新代码到 v3.2.8
git pull    # 或下载 v3.2.8 发布包覆盖

# 3. 执行数据库迁移（自动升级到 0018）
flask db upgrade    # 或按项目既有方式启动时自动迁移

# 4. 启动服务
python run.py
```

迁移 `0018` 新建 `site_jobs`（异步任务进度）与 `site_recycle_bin`（回收站），幂等执行、可降级。

### 二、Redis 8 升级

Docker 部署默认镜像由 `redis:7-alpine` 调整为 `redis:8-alpine`。Redis 8 兼容 7 的协议与持久化格式，升级前建议先保存数据并备份卷：

```bash
docker compose exec redis redis-cli SAVE
docker compose stop redis
docker compose pull redis
docker compose up -d redis
```

若需回退，把镜像改回 `redis:7-alpine` 后启动即可，RDB/AOF 格式向下兼容。

### 三、行为变化

1. **删除站点进入回收站**：内容保留 30 天，期间可在「站点回收站」恢复；到期后系统先自动备份再彻底删除。彻底删除仅超管可操作。
2. **证书检查只读**：每天 08:00 检查 `/etc/letsencrypt/live/{域名}/cert.pem`（可用 `SSL_CERT_ROOT` 覆盖），剩余天数不超过 10 天时写审计并发送提醒；**不会自动申请或续签**。多进程部署可用 `python scripts/check_ssl_expiry.py --strict` 作为定时兜底。
3. **站点克隆不复制上传资产**：克隆站内容中的 `/uploads/site{源站}/` 仍指向源站文件；站点级备份/导入会复制资产并重建索引。
4. 新增全局设置：`ssl_expiry_warn_days`、`ssl_expiry_notify_enable`、`ssl_expiry_notify_channels`、`site_backup_keep_days`、`site_backup_max_unzip_mb`。
5. **JWT 回退密钥按站点派生**：非默认站点未配置 `jwt_secret_key` 时，不再共用默认站点密钥，而是以应用级密钥 + 站点 id 派生；升级后这类站点此前签发的 token 会失效，需重新登录获取。默认站点与已显式配置密钥的站点不受影响。

---

## v3.2.6 → v3.2.7 升级（2026-11-18）

v3.2.7 是**站群部署与可观测版**：新增 nginx 站点配置生成器与后台部署指南、站点资源面板与每日指标快照、插件站点作用域审计、日志站点标签。**有数据库迁移 `0017`，无新增依赖**。

### 一、升级步骤

```bash
# 1. 停服并备份数据库
cp instance/zhycms.db instance/zhycms.db.bak   # 路径以实际配置为准

# 2. 更新代码到 v3.2.7
git pull    # 或下载 v3.2.7 发布包覆盖

# 3. 执行数据库迁移（自动升级到 0017）
flask db upgrade    # 或按项目既有方式启动时自动迁移

# 4. 启动服务
python run.py
```

迁移 `0017` 新建 `site_metric_snapshots`（`site_id` / `date` 索引，`(site_id, date)` 唯一），幂等执行、可降级。

### 二、已有单站点升级

- **零变化**：不需要修改 nginx，不需要新增容器；站点解析、上传目录、缓存键、权限语义均不变。
- 新增「站点资源」入口（侧边栏 → 全局设置），默认阈值：磁盘 2048 MB、文章 5000、缓存 20000、硬上限 0（不限制）。
- 每日 00:30 自动写入指标快照；也可在资源面板点「刷新」查看实时值。
- 审计导出文件名改为 `audit-site2-YYYYmmdd.csv` / `audit-all-YYYYmmdd.csv`，导出范围不变。

### 三、新增第 2 个站点（8 步）

1. **DNS**：为第二个域名添加 A 记录；若使用子域，添加 `*.example.com` 泛解析。
2. **后台建站**：站点管理 → 新增站点，填写名称、标识、精确域名或子域标签。
3. **生成 nginx**：`python scripts/generate_nginx_sites.py --base-domain example.com --output-dir build/nginx`
4. **检查输出**：确认 `zhycms-site{N}.conf` 中 `server_name` 与日志路径符合预期；默认站点会生成 `server_name _;` 兜底块。
5. **落地配置**：把生成文件复制到 nginx 的 `conf.d`（或 `sites-enabled`）目录。
6. **校验并重载**：`nginx -t && nginx -s reload`。
7. **后台复核**：站点列表 →「部署」查看同一份配置片段与证书状态。
8. **内容初始化**：在站点设置中配置网站名称、主题与栏目；上传目录自动落在 `uploads/site{N}/`。

完整操作与验证清单见 `docs/DEPLOY_MULTI_SITE.md`。

### 四、行为与注意事项

- **部署页只读**：`/admin/sites/<sid>/deploy` 仅展示配置与证书状态，不修改服务器，不写审计。
- **资源面板权限**：`site:manage` 或 `system:settings` 可见；站点管理员仅看到自己授权站点，其他角色 403。
- **插件适配标签**：插件管理页对未适配站群作用域的插件显示橙色标签；可用 `python scripts/audit_plugins_site_scope.py` 复核。内置插件当前全部已适配或属于子表豁免。
- **日志格式**：统一日志增加 `[site=N]`；CLI、迁移、定时任务输出 `[site=-]`。如自定义了 `LOG_FORMAT`，请保留 `%(site_id)s` 占位符。
- **测试**：全量 589 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.7` 三门禁全绿。

---

## v3.2.5 → v3.2.6 升级（2026-11-17）

v3.2.6 是**站点级配置与日志可见性版**：消息通知、编辑设置、内容 API 改为按站点配置；审计/登录日志仅超级管理员与站点管理员可见且站点管理员仅限授权站点；Redis 缓存页仅超级管理员可见。**有数据库迁移 `0016`，无新增依赖**。

### 一、升级步骤

```bash
# 1. 停服并备份数据库
cp instance/zhycms.db instance/zhycms.db.bak   # 路径以实际配置为准

# 2. 更新代码到 v3.2.6
git pull    # 或下载 v3.2.6 发布包覆盖

# 3. 执行数据库迁移（自动升级到 0016）
flask db upgrade    # 或按项目既有方式启动时自动迁移

# 4. 启动服务
python run.py
```

迁移 `0016` 为 `login_logs` 新增 `site_id` 列与索引，幂等执行、可降级（SQLite 通过 batch 方式回滚）。

### 二、升级后行为与注意事项

- **日志可见性**：审计日志与登录日志仅超级管理员、站点管理员可见；站点管理员仅能看到自己 `site_admin` 授权站点的日志。列表、筛选、导出、清理与仪表盘均按该范围过滤。内容审核员、只读查看员不再拥有 `system:audit_log`。
- **存量登录日志**：迁移前的记录 `site_id` 为 NULL，仅超级管理员可见；升级后的新登录按所属站点记录。
- **站点级设置**：消息通知（`notify_*` / `form_notify_*`）、编辑设置（`editor_default_mode`）、内容 API（`api_*` / `jwt_*`）改为站点级。未配置的站点回退到默认站点 0 的存量值，单站点部署行为不变；多站点请在「站点设置」中为各站点分别配置。
- **内容 API 密钥**：分站配置 `jwt_secret_key` 后，该站点已签发的旧 token 会立即失效，需重新登录获取；未单独配置时仍回退默认站点密钥与 `SECRET_KEY`。
- **Redis**：「全局设置 → Redis 缓存」仅超级管理员可见，站点管理员访问返回 403。
- **测试**：全量 569 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.6` 三门禁全绿。

---

## v3.2.4 → v3.2.5 升级（2026-11-17）

v3.2.5 是**后台菜单分类版**：原「系统设置」把站点级与全局级配置混在一起，现按作用域拆分成两组。**无数据库迁移、无新增依赖**。

### 一、升级步骤

```bash
# 1. 停服并更新代码到 v3.2.5
git pull    # 或下载 v3.2.5 发布包覆盖

# 2. 启动服务（无迁移）
python run.py
```

### 二、升级后行为与注意事项

- **站点设置（当前站点）**：网站设置、SEO 默认配置、SEO 高级、主题管理；切换站点后修改的是该站点自己的配置。
- **全局设置（全站共用）**：站点管理、插件管理、上传配置、上传安全、消息通知、后台安全、登录日志、内容 API、国际化、搜索设置、编辑设置、Redis 缓存。
- **站点管理员**：仍可访问全局配置项（v3.2.3 授权语义不变），但「站点管理」「插件管理」入口不再展示；这些功能本身仍受权限拦截。
- **功能无变化**：仅调整菜单归类与面包屑，页面地址、权限点、配置项均不变。
- **测试**：全量 562 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.5` 三门禁全绿。

---

## v3.2.3 → v3.2.4 升级（2026-11-17）

v3.2.4 是**密码策略可配置版**：后台管理员密码复杂度不再写死，超级管理员可在「全局设置 → 后台安全」调整最低位数与必含字符类型。**无数据库迁移、无新增依赖**。

### 一、升级步骤

```bash
# 1. 停服并更新代码到 v3.2.4
git pull    # 或下载 v3.2.4 发布包覆盖

# 2. 启动服务（无迁移）
python run.py
```

### 二、升级后行为与注意事项

- **默认不变**：仍为 v3.1.10 的严格策略（至少 12 位，含大写字母、小写字母、数字、特殊字符），未主动修改时行为与升级前一致。
- **调整入口**：超管登录后进入「全局设置 → 后台安全 → 管理员密码复杂度」，可设置最低位数（6-64）并勾选大写/小写/数字/特殊字符要求；策略对全部后台账号生效，非超管看不到该卡片且提交无效。
- **弱策略提醒**：最低位数低于 8 位时，保存前弹出确认框提示安全风险，确认后保存并在页面提示 warning。
- **表单联动**：初始化向导、个人改密、账号新建/重置密码的 `minlength` 与提示文案随当前策略渲染。
- **存量密码**：仅约束新设置/重置的密码，已有密码哈希不回溯校验。
- **全局生效**：`password_` 属于全局设置前缀，站点切换不会改变密码策略。
- **测试**：全量 560 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.4` 三门禁全绿。

---

## v3.2.2 → v3.2.3 升级（2026-11-17）

v3.2.3 是**角色体系站点化版**：新增「站点管理员」预设角色，账号角色可按站点分配并支持一人多站多角色；站点管理员只能在授权站点内管理账号。**有数据库迁移 `0015`、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份数据库（迁移含唯一约束改造）
# 1. 停服并更新代码到 v3.2.3
git pull    # 或下载 v3.2.3 发布包覆盖

# 2. 启动服务（自动执行迁移 0015）
python run.py
```

> 迁移幂等；新库由模型直接建好 `site_id` 与站点化唯一约束，升级时逐项检查后跳过。
> 回滚：`alembic downgrade 0014` 恢复 `(user_id, role_id)` 全局唯一；若同一账号同一角色已被分配到多个站点，会在任何 DDL 之前预检中止（不会半降级）。

### 二、升级后行为与注意事项

- **存量账号**：升级前已有的角色记录 `site_id` 为 `NULL`，语义不变（全局角色，全站可见）；若账号同时存在 `UserSitePermission` 显式站点绑定，仍以绑定为准。
- **新分配**：进入「账号管理 → 新增/编辑」，在「站点专属权限」表为每个站点选择角色（站点管理员/内容审核员/内容编辑/只读查看员），只在该站点生效。
- **站点管理员**：拥有指定站点的设置、用户、审计、栏目、内容、页面构建与表单管理权限；不能增删站点、不能执行备份/迁移等平台级操作，也不能进入「角色权限」页。
- **添加边界**：超级管理员可在任意站点分配角色；站点管理员只能在自己有权限的站点内添加角色，且只能管理角色全部落在该范围内的账号。
- **一人多站**：同一账号可在多个站点分别拥有角色，登录后通过站点切换器切换。
- **测试**：全量 553 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.3` 三门禁全绿。

---

## v3.2.1 → v3.2.2 升级（2026-11-17）

v3.2.2 是**站群内容隔离补全版**：教程、页面构建、上传索引、第三方绑定新增 `site_id` 并改为站点级唯一约束，补齐删站检查、缓存失效、浏览量合并、插件 SQL 搜索与平台级后台入口。**有数据库迁移 `0014`、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份数据库（迁移含唯一约束改造）
# 1. 停服并更新代码到 v3.2.2
git pull    # 或下载 v3.2.2 发布包覆盖

# 2. 启动服务（自动执行迁移 0014）
python run.py
```

> 迁移幂等；建站点级唯一索引前会预检「站内重复」，冲突时在任何 DDL 之前中止并输出清单，请先清理后重试。
> 回滚：`alembic downgrade 0013` 会恢复全局唯一约束；若存在跨站重复的 `slug/provider+openid` 会预检中止（不会半降级）。

### 二、升级后行为与注意事项

- **教程插件**：分类与教程按站点隔离，`slug` 仅需站内唯一；升级前数据归属默认站点 0。演示数据初始化只清理当前站点。
- **页面构建**：每个站点各自维护首页/单页/列表页/详情页布局；跨站访问编辑器返回 404。
- **上传文件**：去重按站点隔离（不同站点相同内容不再复用同一 URL）；新文件落在 `uploads/site{N}/<子目录>/<日期>/`，**历史文件与 URL 保持原路径可直接访问**。
- **删除站点**：存在教程、页面构建、上传索引或第三方绑定时会阻止删除并提示条数。
- **备份/系统监控**：收敛为平台级运维，仅超管或拥有 `site:manage` 的账号可用。
- **搜索**：产品/招聘的 SQL 兜底检索按当前站点过滤；旧版第三方插件的 `sql_search` 无 `site_id` 参数时仍兼容。
- **测试**：全量 539 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.2` 三门禁全绿。

---

## v3.2.0 → v3.2.1 升级（2026-11-16）

v3.2.1 是**站群缺陷修复版**：闭环站点权限 `?site=` 绕过、关闭站点未覆盖 API/插件前台蓝本、独立会员会话跨站、站点 SEO 不生效、`0012` 降级半回滚等问题，并加固子域唯一、域名校验、删站检查等边界项。**有数据库迁移 `0013`（`sites.subdomain` 唯一索引）、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份数据库（迁移含唯一索引变更）
# 1. 停服并更新代码到 v3.2.1
git pull    # 或下载 v3.2.1 发布包覆盖

# 2. 启动服务（自动执行迁移 0013）
python run.py
```

> 迁移幂等；`sites.subdomain` 空白值会先规范化为 NULL 再建唯一索引；若存在重复子域会预检中止并输出清单，请先清理后重试。
> 回滚：`alembic downgrade 0012` 会把子域唯一索引还原为普通索引。

### 二、升级后行为与注意事项

- **站点权限生效范围（重要）**：账号在「用户管理」中**做过站点绑定**时，后台内容访问、`?site=` 切换与站点切换器均限制在绑定站点内（越权返回 403）；**未做任何站点绑定的存量账号保持全站可见**，与升级前完全一致，不会被锁死。
- **站点关闭语义**：`sites.status=closed` 现在同时关闭前台页面、内容 API 与插件前台蓝本；`/api/*` 返回 503 JSON，`/healthz` 固定 200（存活探针不受影响），后台不受影响。
- **独立会员**：`member_scope=isolated` 下会员会话绑定站点，跨站访问按未登录处理（回到原站点仍有效）；`shared` 模式行为不变。
- **站点 SEO**：站点表单中的 `seo_title/seo_keywords/seo_description` 已生效，为空时回退全局 SEO 设置。
- **URL 生成**：仅有子域标签的站点在配置了「站点地址」`site_url` 后，`site_url()` 会生成绝对地址。
- **测试**：全量 516 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.1` 三门禁全绿。

---

## v3.1.10 → v3.2.0 升级（2026-11-15）

v3.2.0 是**站群版**：一个后端实例 + 一个数据库，按「站点」维度切分内容，同时服务多个独立前台站点（独立域名或泛解析子域）。**默认站点 `site_id=0` 恒等变换，单站点部署零感知**（URL、行为、SEO 全部不变）。**有数据库迁移 `0012`、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（迁移含唯一约束改造，务必先备份）
# 1. 停服并更新代码到 v3.2.0
git pull    # 或下载 v3.2.0 发布包覆盖

# 2. 启动服务（自动执行迁移 0012，无需安装新依赖）
python run.py
```

> 迁移幂等，可重复执行；单站点或跨站无重名数据时 `alembic downgrade` 可对称回滚（恢复全局唯一约束、删除 `site_id` 列与 `sites` 表）。
> **多站点数据回滚注意（v3.2.1）**：降级前会预检 `columns.slug` / `fragments.slug` / `settings.key` / `forms.slug` / `banner_groups.slug` / `members.username` 的跨站重复值；存在重复时降级会在执行任何 DDL 前中止并输出冲突清单（需先清理多站点数据或导出后重建）。
> 首次启动若搜索索引为旧 schema，会自动后台全量重建（新增 `site_id` 字段）。

### 二、升级后行为与注意事项

- **单站点零感知（行为不变）**：迁移把现有栏目/文章/碎片/配置/会员与内置插件内容全部归入默认站点 `site_id=0`；解析器在单域名部署下恒返回 0，现有 URL 与后台行为完全一致。站点数 = 1 时后台不显示切换器。
- **启用站群**：后台「系统 → 站点管理」新建站点，填写独立域名（精确匹配）或子域标签（配合泛解析 `*.main.com`）；用该域名/子域访问即进入对应站点。后台顶部切换器切换当前管理站点。
- **slug 唯一性变化（重要）**：`columns.slug` / `fragments.slug` / `forms.slug` / `banner_groups.slug` / `settings.key` / `members.username` 由全局唯一改为**站点内唯一**。单站点部署实际约束不变；多站点下不同站点可复用同名标识。
- **会员模式**：新增全局设置 `member_scope`（默认 `shared`，与现网完全一致；超管可在「站点设置」页切换 `isolated`）。切换为独立模式时，存量会员保留 `site_id=0` 归默认站点，新注册会员按当前访问站点落库。
- **主题**：站点可设置独立主题（`sites.theme`），为空回退全局 `site_theme`；主题文件仍全局共享。
- **搜索**：Tantivy 索引自动加 `site_id` 字段并按站点过滤；Meilisearch 自动把 `site_id` 加入 filterable attributes。升级后建议到「系统 → 搜索」执行一次重建以确保历史文档带站点字段（旧文档缺字段会被自动重建流程覆盖）。
- **缓存**：页面/API/插件缓存键已带站点前缀，升级后建议清空一次缓存（`cache.clear()` 由后台「缓存管理」触发）。
- **插件**：内置插件（form/friend_link/product/recruit/banner/member）已改造完成；第三方插件如自行查询内容表，请按 `docs/PLUGIN_DEV.md` §8.9 接入 `site_id`，否则多站点下会跨站串数据。
- **测试**：全量 498 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py --version 3.2.0` 三门禁全绿。

---

## v3.1.9 → v3.1.10 升级（2026-11-09）

v3.1.10 是**纵深防御与合规加固版本**：闭环 GitCode Issue #14 残留 Low/Info 项与 SAST P3 共 9 项（7 项代码加固 + 2 项纯文档披露）。**无数据库结构变更、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.10
git pull    # 或下载 v3.1.10 发布包覆盖

# 2. 启动服务（无需迁移、无需安装新依赖）
python run.py
```

### 二、升级后行为与注意事项

- **后台管理员密码策略（行为变化）**：后台所有设置新密码入口（初始化向导、个人改密、用户管理新建/编辑/重置）统一要求 ≥12 位且同时包含大写字母、小写字母、数字、特殊字符。**存量密码哈希不受影响可正常登录；前台会员端维持 6 位策略不变**。
- **CORS 通配符收紧（行为变化）**：`api_cors_origins` 保存新值时逐项校验 `http(s)://host[:port]`，拒绝 `*`、`null` 与非 http(s) 项；**存量已配 `*` 不清空、运行时行为不变**，API 设置页显示红色告警建议整改为具体来源列表。
- **加密 fail-open 高可见度告警（可见度变化）**：`ZHYCMS_ENC_KEY` 与 `instance/enc_key` 均不可用时，后台所有页面顶部渲染红色常驻横幅并记 error 日志（每进程一次），「系统设置 → 后台安全」页显示「敏感配置加密：未启用」。**不拒绝启动、不改变加解密读写语义**；请按提示配置 `ZHYCMS_ENC_KEY` 或检查 `instance/enc_key` 权限。
- **主题模板上传审计加严**：含下标内字符串拼接（如 `{{ ''['_'+'_class'+'__'] }}`）的模板将被拒传；官方 8 套主题不受影响（运行期 Jinja 沙箱本已拦截此类绕过，此为审计层冗余防线）。
- **TestingConfig 密钥防护**：非 testing 配置下使用测试固定 SECRET_KEY（`test-secret-key-for-pytest-only`）时启动直接 `SystemExit`，杜绝测试密钥误带生产。
- **CI/依赖治理（仅仓库层面）**：CI 工作流 Actions 已 pin 完整 commit SHA，新增 dependabot 周更（pip + github-actions）；puremagic 替换 python-magic 评估未通过（MIME 识别不一致率过高），**保留 python-magic**。
- **LIKE 通配符转义补齐（行为不变）**：补齐 v3.1.9 遗漏的 6 文件模糊查询转义（审计日志列表/导出、招聘与产品插件的后台列表/API/SQL 回退搜索）；仅修正 `%`/`_` 通配符语义，正常关键词搜索结果不变。
- **SSRF DNS TOCTOU 残余风险（文档建议，VULN-024）**：应用层已在校验时解析 DNS 并逐条判定，但校验与实际请求之间存在理论 TOCTOU 时间窗。**彻底防御需网络层兜底**——请按 SECURITY.md 安全配置基线第 11 条配置出口防火墙自查清单：
  - 禁止应用服务器主动访问内网网段：`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`、`169.254.0.0/16`、`127.0.0.0/8`；
  - 阻断云元数据地址：`iptables -A OUTPUT -d 169.254.169.254 -j DROP`；
  - 云主机开启元数据服务加固（如 IMDSv2 强制 token 模式）；
  - 仅放行确需访问的外部服务端口。
- **Markdown 内联 HTML（文档披露，VULN-019）**：后台 Markdown 允许内联 HTML（标准语义），当前仅后台管理员可编辑、风险可控；若未来开放前台投稿/评论等不可信来源的 Markdown 渲染，必须先接入 `bleach` 白名单过滤（见 SECURITY.md 基线第 12 条）。

---

## v3.1.8 → v3.1.9 升级（2026-11-08）

v3.1.9 是**安全修复版本**：完成 v3.1.8 顺延的 P2-B 全部 6 个 Medium，并闭环 GitCode Issue #14 中唯一 Medium（插件 AST 间接引用绕过），另修复 2 项 Info 项。**无数据库结构变更、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.9
git pull    # 或下载 v3.1.9 发布包覆盖

# 2. 启动服务（无需迁移、无需安装新依赖）
python run.py
```

### 二、升级后行为与注意事项

- **生产 DEBUG 强制阻断（破坏性变更）**：`ZHYCMS_ENV=production` 且 `DEBUG=True` 时应用会直接 `SystemExit` 拒绝启动。请确认生产配置为 `DEBUG=False`；本地开发（`default`/`development`）不受影响，仅打印告警。
- **登录清空会话（行为变化）**：后台登录与会员登录（密码 / 短信 / OAuth / 注册自动登录）会在建立登录态前 `session.clear()`，用于防御会话固定。正常登录与 OAuth 跳转不受影响；登录前临时写入的自定义 Session 键不会保留。
- **JWT 登出即时失效（取决于部署）**：配置了 `REDIS_URL` 的部署，调用 `/api/v1/auth/logout` 后同一 access token 立即返回 401；未配置 Redis 的部署仍为“客户端删除 token + access token 自然过期（默认 15 分钟）”。Redis 运行期故障会降级放行并告警，不影响接口可用性。
- **插件包审计更严格**：`import os as x; x.system(...)`、`x = os.system; x(...)`、`getattr(os, "system")(...)` 等间接引用现会被拒传；合法 `os.path` 别名不受影响。仅影响后台上传的第三方插件包，已安装插件与官方插件行为不变。
- **搜索通配符按字面匹配**：搜索关键词中的 `%`、`_`、`\` 不再作为 LIKE 通配符，而是按普通字符匹配（正常中英文关键词结果不变）。
- **Meilisearch 地址校验**：保存地址时要求 http/https 且主机名合法，内网地址（如 `http://127.0.0.1:7700`、`http://meili:7700`）仍允许；`file://`、`gopher://`、含 userinfo 的地址会被拒绝。

---

## v3.1.7 → v3.1.8 升级（2026-11-06）

v3.1.8 是**安全加固专项**版本（GitCode issue #12，SAST 深度审计 P0+P1）：修复主题模板 SSTI、插件包上传 RCE、敏感凭证明文存储、企业微信/短信 Webhook SSRF、JWT 密钥复用 SECRET_KEY 共 7 个漏洞，并新增 CSP 第三方资源白名单功能。**无数据库结构变更、无新增依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.8
git pull    # 或下载 v3.1.8 发布包覆盖

# 2. 启动服务（无需迁移、无需安装新依赖）
python run.py
```

### 二、升级后行为与注意事项

- **敏感凭证自动加密**：`oss_*_secret`、`*_password`、`api_token`、`jwt_secret_key`、`search_meili_key` 等敏感配置首次读取时自动加密回写（惰性迁移，无需人工干预）。加密密钥来源：环境变量 `ZHYCMS_ENC_KEY` > `instance/enc_key`（首次启动自动生成，权限 0600）。
- **密钥备份**：`instance/enc_key` 务必纳入备份（该目录本应随 `instance/secret_key` 一起备份）。多实例/容器部署请显式配置相同的环境变量 `ZHYCMS_ENC_KEY`，否则各实例加密数据互不通用。
- **密钥轮换**：更换 `ZHYCMS_ENC_KEY` 后已加密数据无法解密（读取返回空串并告警），轮换前请记录各敏感配置明文并在后台重新保存。
- **插件包直传默认关闭（破坏性变更）**：`系统设置 → 插件管理` 的插件 zip 直传默认禁用；确需上传请在该页显式开启「允许直接上传插件包」，且上传包需通过静态源码审计（含 `os.system`/`subprocess`/`eval(` 等高危调用的包将被拒传）。已在磁盘上的存量插件不受影响。
- **主题包上传审计**：含 `__class__`/`config[`/`getattr`/`os.` 等危险标识符的模板将被拒传；官方 8 套主题不受影响。
- **JWT 密钥独立**：`jwt_secret_key` 不再回退复用 SECRET_KEY，未配置时启动自动生成并加密持久化。**升级后已签发的存量 JWT 全部失效**（签名密钥变更），API 客户端需重新登录获取 Token。
- **CSP 白名单（新增功能）**：站点需引用第三方脚本/样式/字体/图片时，在「系统设置 → 后台安全 → CSP 第三方资源白名单」按指令逐行配置来源（`https://cdn.example.com` 或 `*.example.com`），保存后即时生效；`frame-ancestors` 与 SVG 沙箱策略不开放配置。

---

## v3.1.6 → v3.1.7 升级（2026-11-03）

v3.1.7 是**稳定性修复**版本（非破坏性）：修复后台批量操作 403、Tantivy 全站重建索引超时、数据库迁移插件在 1000+ 行且含孤儿外键数据时失败。**无数据库结构变更、无新增依赖、无配置变更**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.7
git pull    # 或下载 v3.1.7 发布包覆盖

# 2. 启动服务（无需迁移、无需安装新依赖）
python run.py
```

### 二、升级后行为

- **批量操作**：文章/栏目的批量删除、归档、发布、移动、提交审核正常运行，不再 403；勾选多行均会提交。
- **重建索引**：「系统设置 → 搜索设置 → 重建索引」提交后立即返回，后台执行并自动刷新进度；重建期间可继续正常编辑内容，完成后的增量变更会自动补索引。
- **数据库迁移**：源库存在孤儿外键时会在迁移前给出「表.列 → 孤儿行数」报告；可空列可勾选「自动置空孤儿外键（可空列）」，非空列需先清理源数据。
- 已确认新建、编辑、删除、发布/归档文章均会增量更新索引，无需在每次内容变更后手动重建。

---

## v3.1.5 → v3.1.6 升级（2026-11-01）

v3.1.6 是**异常吞噬专项治理**版本（非破坏性）：全库通用异常捕获点统一补充中文 `warning` 留痕，可明确判定的场景收窄为具体异常类型；插件加载/钩子/菜单等必须隔离的失败点保留宽捕获并加 `# 插件隔离：...` 注释。**无数据库结构变更、无新增依赖、无配置变更**，返回值、状态码与页面输出均未改变。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.6
git pull    # 或下载 v3.1.6 发布包覆盖

# 2. 启动服务（无需迁移、无需安装新依赖）
python run.py
```

### 二、升级后行为（无感保证）

- **功能与页面零变化**：仅异常分支的处理方式与日志输出调整，正常业务路径无额外开销。
- **日志量略有增加**：新增记录均为 `WARNING` 级别且只在原本被静默吞噬的异常分支触发，便于排障定位。
- **插件故障仍被隔离**：单个插件的加载失败、钩子异常、菜单注册失败不会拖垮宿主，行为与旧版一致，只是现在会留下 warning 日志。
- **文章审核动作改为单事务提交**：提交审核 / 审核通过 / 审核驳回 / 发布 / 归档统一由 `app/services/workflow_service.py` 状态机处理，状态变更与版本快照原子生效；操作入口、提示文案与权限判定保持不变。

### 三、可选的工程化门禁

仓库新增 `scripts/check_excepts.py`（配套白名单 `scripts/excepts_whitelist.txt`），并在 GitHub Actions 增加 `excepts-gate` 作业。本地自检：

```bash
python scripts/check_excepts.py    # 输出 OK 且退出码 0 即合规
```

该门禁仅用于开发期约束，与线上运行无关，不装也不影响使用。

### 四、注意事项

- **无数据库迁移**：`flask db upgrade` 执行后仍停留在 `0011`，属正常现象。
- **降级**：回退代码后无需任何数据库操作。
- 测试：全量 395 项通过；`check_excepts.py` / `check_constants.py` / `check_release.py` 三门禁全绿。

---

## v3.1.4 → v3.1.5 升级（2026-11-01）

v3.1.5 是**编辑器能力扩展**版本（非破坏性）：后台富文本（文章正文、单页栏目内容、富文本碎片，含各自多语言译文字段）新增 Markdown 编辑模式，表单内一键切换「富文本 | Markdown」，Markdown 模式带实时预览；「系统设置 → 编辑设置」可将新建内容的默认模式改为 Markdown。**有数据库结构变更（迁移 `0011`：5 张表各新增 `*_md` / `*_format` 两列），新增 1 个 Python 依赖 `markdown`**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.5
git pull    # 或下载 v3.1.5 发布包覆盖

# 2. 更新依赖（新增 markdown>=3.7,<4.0，纯 Python 包，体积小）
pip install -r requirements.txt    # 生产环境另装 requirements-prod.txt

# 3. 启动服务（自动执行迁移 0011：加列 + 幂等种子 editor_default_mode='ckeditor'）
python run.py
```

### 二、升级后行为（无感保证）

- **默认编辑模式仍为富文本（CKEditor）**，工具栏、上传、从 Word 导入等能力不变；文章表单仅新增编辑器顶部的「富文本 | Markdown」切换按钮。
- **老内容打开方式不变**：存量文章/栏目/碎片的 `*_format` 列默认为 `'html'`，编辑时永远以 CKEditor 打开。
- **前台零改动**：`content` 列始终存储 HTML（Markdown 模式保存时服务端渲染后写入），8 套主题、搜索、内容 API、RSS/Sitemap 均不受影响。
- 想把 Markdown 设为新建内容的默认模式：后台「系统设置 → 编辑设置」切换即可；该设置仅影响新建内容。

### 三、数据库变更明细（迁移 0011，自动执行）

| 表 | 新增列 | 类型 / 默认 |
| --- | --- | --- |
| `articles` / `article_translations` | `content_md`、`content_format` | `Text NULL`、`String(16) NOT NULL DEFAULT 'html'` |
| `columns` / `column_translations` | `page_content_md`、`page_content_format` | 同上 |
| `fragments` | `value_md`、`value_format` | 同上 |
| `settings` | 种子键 `editor_default_mode='ckeditor'` | 幂等插入，已有值不覆盖 |

所有新列**均无索引**，兼容 MySQL 5.6 的索引前缀限制。降级（`flask db downgrade`）会删除上述列与种子键——`content` 中的 HTML 不受影响，但 Markdown 原文（`*_md`）会丢失，请谨慎操作。

### 四、注意事项

- **Markdown 模式切换是有损提示的**：CKEditor 的表格样式、字体字号、颜色、对齐等 Markdown 无法表达，从富文本切到 Markdown 时会弹二次确认；未保存前切换不落库，刷新即可放弃。
- **版本回滚**：快照只存 HTML，回滚后该文章强制以富文本格式打开（`content_format='html'` 并清空 `content_md`），回滚成功提示已注明。
- **依赖缺失兜底**：若未装 `markdown` 包，后台不会 500，Markdown 内容降级为纯文本转义并写告警日志；「编辑设置」页会显示依赖缺失状态。
- 测试：新增 24 项（渲染/双写契约 + 三处保存链路 + 设置页 + 版本回滚），全量 395 项通过。

---

## v3.1.3 → v3.1.4 升级（2026-10-24）

v3.1.4 是**依赖腐化专项治理**版本：全文搜索引擎从停更的 Whoosh + jieba 切换为活跃维护的 **Tantivy（Rust 内核）+ pkuseg 中文分词（spacy-pkuseg）**；redis 约束放宽至 `<9.0`；开发依赖 pytest / pytest-cov 约束放宽；CI 矩阵扩展 Python 3.13 / 3.14（实验性）。**有数据迁移 `0010`（仅改写 `settings.search_engine` 取值 whoosh → tantivy），无数据库结构变更**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.4
git pull    # 或下载 v3.1.4 发布包覆盖

# 2. 更新依赖（移除 Whoosh/jieba，新增 tantivy/spacy-pkuseg；redis 放宽）
pip install -r requirements.txt    # 生产环境另装 requirements-prod.txt

# 3. 启动服务（自动执行迁移 0010，并后台自动重建全文索引）
python run.py
```

启动后可在后台「系统设置 → 搜索设置」查看索引健康状态；重建期间前台搜索自动回退 SQL LIKE，不中断服务。

### 二、pkuseg 模型下载说明（重要）

pkuseg 分词器**首次初始化时需联网下载约 60MB 模型文件**（`spacy_ontonotes.zip`，托管于 GitHub Releases）到 `~/.pkuseg/`（可用环境变量 `PKUSEG_HOME` 指定其他路径）。模型就位前：

- 前台搜索**不受影响**：分词器初始化失败会告警并自动回退 SQL LIKE 实时查询；
- 文章保存时的索引更新会告警跳过，待模型就位后到后台「搜索设置」点一次「重建索引」即可补齐。

**模型文件地址**（二选一，国内网络建议用镜像）：

| 类型 | 下载地址 |
| --- | --- |
| 官方（GitHub Releases，境外网络） | https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip |
| 镜像（ghfast.top，国内推荐） | https://ghfast.top/https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip |

> 镜像为 GitHub Releases 资源的反代加速，文件内容与官方完全一致；如该镜像失效，可将 URL 前缀替换为其他 GitHub 加速镜像（如 `ghproxy.net`、`gh-proxy.com`）。

**离线 / 内网部署预置方法**（模型就位后完全离线运行）：

```bash
# 1. 创建目录
mkdir -p ~/.pkuseg/spacy_ontonotes
cd ~/.pkuseg

# 2. 下载模型包（二选一）
#    方式 A：境外网络（直连 GitHub）
curl -L -o spacy_ontonotes.zip \
  https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip

#    方式 B：国内网络（ghfast.top 镜像，与上面 URL 内容一致）
curl -L -o spacy_ontonotes.zip \
  https://ghfast.top/https://github.com/explosion/spacy-pkuseg/releases/download/v0.0.26/spacy_ontonotes.zip

# 3. 解压（必须手动解压！见下方注意事项）
unzip spacy_ontonotes.zip -d spacy_ontonotes/

# 4. 验证：应能看到 features.msgpack 与 weights.npz 两个文件
ls -la spacy_ontonotes/
# 预期输出包含：features.msgpack、weights.npz
```

> **注意：仅放置 zip 不够**——spacy-pkuseg 仅在「zip 不存在」时才会自行下载并解压；预置 zip 后必须手动解压出 `spacy_ontonotes/` 目录（内含 `features.msgpack` 与 `weights.npz`），否则初始化会报 `FileNotFoundError: unigram_word.txt`。
> Docker 官方镜像构建期已内置模型预热，无需任何处理。

### 三、行为变化与兼容性

| 项目 | v3.1.3 | v3.1.4 | 升级影响 |
| --- | --- | --- | --- |
| 全文搜索默认引擎 | Whoosh + jieba 中文分词（纯 Python） | Tantivy + pkuseg（spacy-pkuseg） | 迁移 0010 自动切换存量配置；启动后自动后台重建索引，无需手动点击 |
| 搜索设置引擎选项 | whoosh / meilisearch / sql | tantivy / meilisearch / sql | 选择逻辑不变；残留旧值（whoosh）告警并回退 SQL LIKE，不抛异常 |
| 索引存储内容 | 标题/正文/摘要等全量 stored | 仅存 uid / 类型 / 记录 ID，标题等仅索引；结果回库取原文（水合） | 搜索结果始终为数据库最新原文，无陈旧快照；多语言解析与前台一致 |
| 索引目录 | `instance/search_index/<locale>/`（Whoosh 格式） | 同路径（Tantivy 格式，`meta.json` 为标志文件） | 首次启动检测到索引缺失自动清空旧文件并重建 |
| redis 依赖 | `>=5.0,<6.0` | `>=5.0,<9.0` | 允许升级 redis-py 7.x/8.x；现有 5.x 环境不强制升级 |
| Python 支持 | 3.10 / 3.11 / 3.12 | + 3.13（CI 必过）、3.14（实验性） | 生产建议仍用 3.10–3.12；Docker 镜像维持 3.12-slim |
| `CMS_VERSION` | `3.1.3` | `3.1.4` | 后台页脚版本号自动更新 |
| 移除依赖 | Whoosh、jieba | — | `pip install` 后可手动 `pip uninstall whoosh jieba` 清理 |

### 四、升级后验证清单

- [ ] 应用启动日志执行迁移 `0010`（`search_engine` 取值切换），无报错
- [ ] 启动日志出现后台重建索引提示（或 `instance/search_index/<locale>/meta.json` 已生成）
- [ ] 后台页脚版本号显示 v3.1.4
- [ ] 后台「系统设置 → 搜索设置」引擎显示 Tantivy，索引健康状态正常
- [ ] 前台 `/search` 用中文关键词检索已发布文章能命中，结果标题为原文（无分词空格）
- [ ] 文章新建/修改/删除后搜索结果同步更新

---

## v3.1.2 → v3.1.3 升级（2026-10-15）

v3.1.3 是**性能与并发健壮性**版本（GitCode issue #3 四项中危 M7-M10）：Setting 请求级缓存、浏览量缓存累加+周期合并、首页 N+1 治理、用户名唯一性竞态兜底。**无数据库结构变更、无新增 Python 依赖，覆盖代码重启即可**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.3
git pull    # 或下载 v3.1.3 发布包覆盖

# 2. 无新增依赖、无数据库迁移，启动服务
python run.py
```

### 二、行为变化与兼容性

| 项目 | v3.1.2 | v3.1.3 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0009 | 不变 | 无迁移，重启即用 |
| 设置读取（M7） | 每次 `get()` 一条 SQL | 请求级整表缓存，同请求后续读零 SQL | 正常使用无感知；后台改设置后同请求立即生效，跨请求本就读新值 |
| 浏览量（M8） | 每次详情访问即时写库；整页缓存命中时**不计数** | 缓存累加 + 60s 周期 / 200 次阈值合并；**缓存命中同样计数** | **语义变化**：计数为近似值（误差窗口 ≤ 60s 或 200 次）；修复了缓存开启时计数不增长的缺陷 |
| 首页（M9） | 逐栏目子查询，单页 20+ 条 SQL | 批量拉取 3 条 SQL + 栏目树请求级缓存 | 页面内容与排序不变，仅减少查询次数 |
| 用户名重复（M10） | 并发竞态下 500 | 捕获 `IntegrityError` 回退「用户名已存在」 | 正常操作无感知，并发提交不再 500 |
| `CMS_VERSION` | `3.1.2` | `3.1.3` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无（APScheduler 已有） | — |

### 三、升级后验证清单

- [ ] 应用启动日志无报错、无新迁移执行
- [ ] 后台页脚版本号显示 v3.1.3
- [ ] 打开首页与文章详情正常渲染，浏览量随访问增长（合并周期约 60s，可在「文章管理」列表核对）
- [ ] 后台改任意设置项后前台同请求/下一请求生效
- [ ] 后台新增重复用户名账号 → 提示「用户名已存在」而非 500

---

## v3.1.1 → v3.1.2 升级（2026-10-13）

v3.1.2 是**安全修复**版本（GitCode issue #2 五项中危 M1-M5）：表单整数输入保护、上传子目录路径白名单、CKEditor 反射型 XSS 防护、SVG 上传管控、登录验证码一次性消费。**无数据库结构变更、无新增 Python 依赖，覆盖代码重启即可**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.2
git pull    # 或下载 v3.1.2 发布包覆盖

# 2. 无新增依赖、无数据库迁移，启动服务
python run.py

# 3. （曾使用 SVG LOGO 的站点）到后台「上传安全」打开 SVG 开关
#    后台 → 系统设置 → 上传安全 → 勾选「允许上传 SVG 图片」
```

### 二、行为变化与兼容性

| 项目 | v3.1.1 | v3.1.2 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0009 | 不变 | 无迁移，重启即用 |
| 表单整数输入（M1） | 非数字直接 500 | `safe_int` 回退默认值 | 不再因异常输入 500，正常使用无感知 |
| 上传子目录（M2） | 无白名单，`../` 可穿 | 白名单 + 二次校验，非法回退 `common` | 正常 `type` 取值（common/image/file/...）不受影响；恶意构造会被归一化 |
| CKEditorFuncNum（M3） | 直接拼入 `<script>`，可反射 XSS | 仅 `^\d{1,6}$`，非法 400 + html.escape | 标准 CKEditor 调用 unaffected |
| SVG 上传（M4） | LOGO 表单允许 SVG，可执行内联脚本 | 默认 `upload_allow_svg=off`，开启后内容嗅探 + 512KB + sandbox CSP | **破坏性**：默认拒绝 SVG，需到「上传安全」开启；已有 SVG 静态响应附加 sandbox CSP（仅展示样式，不执行脚本） |
| 登录验证码（M5） | 密码错误分支不失效，可复用 | 无论对错先 `session.pop` | 验证码每次提交即失效，符合常识 |
| `CMS_VERSION` | `3.1.1` | `3.1.2` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无 | — |

### 三、升级后验证清单

- [ ] 应用启动日志无报错、无新迁移执行
- [ ] 后台页脚显示版本号 `3.1.2`
- [ ] 后台文章/栏目/碎片等表单 `sort_order` 留空或填非数字提交返回 200/302，不再 500
- [ ] 富文本编辑器上传图片仍可正常工作（CKEditorFuncNum 校验通过）
- [ ] 上传 `evil.svg` 提示「SVG 上传默认关闭」；开启后再传 `<script>` SVG 提示「含危险脚本片段」
- [ ] 登录页验证码错误后再次提交同码提示「验证码错误」

---

## v3.1.0 → v3.1.1 升级（2026-10-11）

v3.1.1 是**安全修复**版本（GitCode issue #1 高危项）：内容 API 鉴权改为默认拒绝（fail-closed），全站引入 CSRF 同步 Token 校验。**无数据库结构变更、无新增 Python 依赖，覆盖代码重启即可**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.1
git pull    # 或下载 v3.1.1 发布包覆盖

# 2. 无新增依赖、无数据库迁移，启动服务
python run.py

# 3. （使用内容 API 的站点）到后台生成/确认 API 令牌
#    后台 → 内容 API 设置 → 复制「API 令牌」下发给调用方
```

### 二、行为变化与兼容性

| 项目 | v3.1.0 | v3.1.1 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0009 | 不变 | 无迁移，重启即用 |
| 内容 API 鉴权（H1） | `api_token` 为空时匿名放行 | 未配置令牌一律 401（fail-closed） | **破坏性行为变更**：默认安装的 `/api/v1/*` 不再可匿名读取。调用方必须在后台「内容 API」生成令牌并以 `X-API-Token` 请求头携带；已配置令牌的站点调用方式不变 |
| CSRF 防护（H2） | 仅 Origin/Referer 同源校验 | 全站 Session 绑定 CSRF Token，POST/PUT/PATCH/DELETE 强制校验 | 浏览器端表单/jQuery/fetch 由模板与 `app/static/js/csrf.js` 自动携带，正常使用无感知；**自研脚本调用的状态变更接口需自行携带 `_csrf_token` 字段或 `X-CSRF-Token` 头**（先 GET 任一页面取 meta `csrf-token`）。`/api/*`、`/healthz` 豁免 |
| 第三方回调 | — | 若存在外部直接 POST 的回调端点需评估 | 当前核心与官方插件无此类端点；如有自建插件需在实现中加入 Token 校验适配或改为带鉴权头的调用 |
| `CMS_VERSION` | `3.1.0` | `3.1.1` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无 | — |

### 三、升级后验证清单

- [ ] 应用启动日志无报错、无新迁移执行
- [ ] 后台页脚显示版本号 `3.1.1`
- [ ] 后台登录、文章/栏目/碎片等后台表单保存正常（CSRF 自动携带）
- [ ] 前台留言/表单插件提交正常（前台主题已自动注入 Token）
- [ ] 使用内容 API 的站点：调用方携带 `X-API-Token` 后返回 200；不携带时返回 401
- [ ] 未配置 API 令牌时 `curl /api/v1/site` 返回 401（fail-closed 生效）

---

## v3.0.x → v3.1.0 升级（2026-10-10）

v3.1.0 是**数据库迁移插件**版本：新增官方内置插件 `db_migrator`（默认不启用），后台一键把 SQLite 开发库迁移到 MySQL / PostgreSQL（建表 → 按外键依赖逐表复制数据 → PostgreSQL 重置自增序列 → 同步 Alembic 版本号），支持连接测试、目标库非空保护、迁移后免重启热切换引擎。同时修复文章批量操作不更新搜索索引、后台用户管理表单字段脱节两类问题。**无数据库结构变更、无新增 Python 依赖，覆盖代码重启即可**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.1.0
git pull    # 或下载 v3.1.0 发布包覆盖

# 2. 无新增依赖、无数据库迁移，启动服务
python run.py
```

### 二、行为变化与兼容性

| 项目 | v3.0.x | v3.1.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0009 | 不变 | 无迁移，重启即用 |
| 文章批量操作 | 只清栏目缓存 | 逐篇更新搜索索引 | 修复性变更：批量发布/撤回/删除/归档/移动/提交审核后 Whoosh 等索引与数据库保持一致；使用 SQL LIKE 后端的站点无感知 |
| 后台用户管理 | 表单字段与业务层脱节 | 表单模板对齐 `user_service` | 修复「两次密码一致却提示不一致」、新增账号默认禁用、角色未绑定、重置密码校验失败等问题；非超管无法再通过表单授予超管权限 |
| 新增插件 | — | `db_migrator`（内置，**默认不启用**） | 不启用时行为无任何变化；插件管理中启用后出现「数据库迁移」菜单 |
| `CMS_VERSION` | `3.0.0` | `3.1.0` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无 | 迁移目标库驱动（PyMySQL/psycopg2-binary）已在 requirements.txt 中 |

### 三、使用数据库迁移插件（可选）

本地用 SQLite 开发、上线换 MySQL / PostgreSQL 的场景：

1. 后台 **插件管理** → 启用 **数据库迁移**。
2. 进入 **系统设置 → 数据库迁移**，填写目标库连接信息（需先在数据库服务器上建好空库）。
3. 点「测试连接」确认可达 → 点「开始迁移」。
4. 生效方式二选一：
   - 勾选 **迁移后立即切换**：热切换引擎免重启即时生效（失败自动回滚配置）；
   - 不勾选：迁移完成自动写入 `instance/db_config.json`，**重启应用**后生效（删除该文件即可放弃切换）。
5. 目标库与本系统同名的表已有数据时会拒绝迁移；确认清空重迁请勾选「覆盖目标库已有数据」。

### 四、升级后验证清单

- [ ] 应用启动日志无报错、无新迁移执行
- [ ] 后台页脚显示版本号 `3.1.0`
- [ ] 文章批量发布/删除后，前台搜索结果状态正确（索引型后端重点验证）
- [ ] 后台新增账号：两次输入一致密码不再误报不一致，账号默认启用、角色绑定成功
- [ ] （可选）启用数据库迁移插件后「系统设置」下出现「数据库迁移」菜单，未启用时不出现

---

## v2.6.x → v3.0.0 升级（2026-09-15）

v3.0.0 是**可视化页面构建器**版本：自研拖拽式构建器覆盖首页/单页/列表页/文章详情页，24 个内置组件、草稿/发布/修订回滚、中英双语与会员可见性；默认布局按「当前主题 fixture → 核心回退 → 已启用插件贡献片段」三层合并，轮播图/产品/招聘/教程四个内容型插件启用后新首页开箱即用。采用「构建器为主、手写模板永久兜底」双轨策略。**数据库结构变更**：新增迁移 `0009`（`builder_pages` / `builder_revisions` 两张表）。**无新增 Python 依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v3.0.0
git pull    # 或下载 v3.0.0 发布包覆盖

# 2. 无新增依赖，启动服务（首次启动自动执行迁移 0009）
python run.py
```

### 二、行为变化与兼容性

| 项目 | v2.6.x | v3.0.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0008 | 0009（`builder_pages` / `builder_revisions`） | **自动迁移**，只建新表，存量数据不受影响 |
| 前台页面 | 全部走手写主题模板 | 仅**已发布**构建布局的页面走构建器，其余仍走手写模板 | 未使用构建器前行为与 v2.6.x 完全一致；删除构建记录即回退手写模板 |
| 后台菜单 | — | 新增「页面构建」一级菜单（`builder:manage` 门控） | 需给相关角色补授权后可见 |
| 默认布局 | — | 按当前启用主题 fixture 解析，并叠加已启用插件贡献片段 | 仅影响**之后新建/重置**的默认布局，已有草稿与已发布页不被改写 |
| 第三方主题上传 | 仅校验模板 | 可自带 `builder/<scope>.json`，上传时校验布局 JSON | 不携带 builder JSON 的主题照常上传，运行时回退核心默认布局 |
| 插件启用 | 依赖/版本校验 | 新增布局片段校验（片段非法拒绝启用） | 现有插件未携带片段，校验自动跳过，行为不变 |
| `CMS_VERSION` | `2.6.4` | `3.0.0` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无 | 编辑器为原生 ES module，无 Node 构建链 |

### 三、开始使用页面构建器（可选）

1. 后台 **页面构建** → 选择页面类型（首页/单页/列表页/文章详情）→ 从默认布局初始化。
2. 编辑器内拖拽组件、配置属性（支持中英双语文案、语言白名单、会员限定）。
3. 点「发布」后对应页面切换为构建器渲染；修订历史支持一键回滚。
4. 启用轮播图/产品/招聘/教程插件后，新建首页默认布局自动包含对应区块（轮播首屏 prepend，产品/招聘/教程区块 append），可在编辑器中调整或删除。

### 四、升级后验证清单

- [ ] 应用启动日志出现 Alembic 迁移信息（`0009`），无报错
- [ ] 后台页脚显示版本号 `3.0.0`
- [ ] 前台所有页面显示与升级前一致（未使用构建器时零变化）
- [ ] 后台出现「页面构建」菜单，可新建首页并正常保存/发布/回滚
- [ ] （可选）发布首页布局后前台首页走构建器渲染，删除构建记录后回退手写模板
- [ ] （可选）启用 banner/product/recruit/tutorial 插件后新建首页，默认布局含对应区块
- [ ] `flask db current` 显示当前版本为 `0009`

---

## v2.6.3 → v2.6.4 升级（2026-09-12）

v2.6.4 是**前台会员体系 + 插件依赖治理**版本：新增社区插件「前台用户中心」（member），核心新增 `Column.member_only` 字段与前台访问守卫，插件系统新增依赖/继承/最低版本强校验。**数据库结构变更**：新增迁移 `0008`（给 `columns` 表补 `member_only` 列，默认 `FALSE`），member 插件首次启用时自动建三张会员表。**无新增 Python 依赖**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v2.6.4
git pull    # 或下载 v2.6.4 发布包覆盖

# 2. 无新增依赖，启动服务（首次启动自动执行迁移 0008）
python run.py
```

> 首次启动自动执行 Alembic 迁移 `0008`，给 `columns` 表补 `member_only` 列（默认 `FALSE`，存量栏目不受影响）。

### 二、行为变化与兼容性

| 项目 | v2.6.3 | v2.6.4 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0007 | 0008（`columns.member_only`） | **自动迁移**，存量栏目 `member_only=FALSE` |
| 前台导航 | 无会员菜单 | navbar 右侧新增会员用户菜单（member 插件启用时） | 未启用 member 插件时输出空串，不影响现有页面 |
| 插件启用 | 仅检查加载成功 | 新增 min_core_version / requires / extends 强校验 | 现有插件未声明新字段，校验全部跳过，行为不变 |
| 插件禁用 | 直接移除 | 新增反向依赖校验（被依赖插件不可禁用） | 无依赖关系的插件不受影响 |
| `CMS_VERSION` | `2.6.3` | `2.6.4` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无 | — |

### 三、启用前台会员体系（可选）

不启用 member 插件的站点行为与 v2.6.3 完全一致。如需启用：

1. 后台 **插件管理** → 启用 `member`（首次启用自动建 `members` / `member_oauths` / `member_sms_codes` 三张表）。
2. 后台 **前台用户中心 → 插件设置**：
   - **基础设置**：注册开关、最小密码长度、注册协议（富文本编辑器）。
   - **短信通道**：默认「日志通道」（验证码写入应用日志，用于测试）；生产环境切换「阿里云短信」或「通用 Webhook」并填写凭证。
   - **微信 / QQ**：填写 AppID / AppSecret 后开启一键登录。
3. 后台 **前台用户中心 → 栏目可见性**：勾选需会员登录才能访问的栏目（树形批量操作）。
4. 前台右上角出现「登录 / 注册」按钮，会员登录后显示头像下拉菜单。

> 未登录用户访问 `member_only` 栏目及其文章会被 302 重定向到登录页；已登录会员可正常访问。

### 四、插件依赖校验（可选）

现有插件无需任何改动。自定义插件如需声明依赖关系，在 `manifest.json` 中添加：

```json
{
  "requires": ["form", "oss_storage"],
  "extends": "member",
  "min_core_version": "2.6.4"
}
```

启用时系统按「最低核心版本 → requires → extends」顺序强校验，不满足则拒绝启用并给出明确错误；禁用被依赖的插件也会被拦截。详见 `PLUGIN_DEPENDENCIES.md`。

### 五、升级后验证清单

- [ ] 应用启动日志出现 Alembic 迁移信息（`0008`），无报错
- [ ] 后台页脚显示版本号 `2.6.4`
- [ ] 前台 8 套主题首页正常显示，navbar 右侧无异常（未启用 member 时无用户菜单）
- [ ] 后台栏目编辑页可见「仅会员可见」开关（启用 member 后）
- [ ] 后台插件管理列表页可见各插件的最低版本/依赖/父插件徽章
- [ ] （可选）启用 member 后，前台右上角出现「登录/注册」，注册并登录后显示头像下拉菜单
- [ ] （可选）`flask db current` 显示当前版本为 `0008`

---

## v2.6.2 → v2.6.3 升级（2026-09-12）

v2.6.3 是**API 鉴权升级 + 行业模板扩充**版本：REST API 鉴权升级为 JWT（access/refresh 双 token），支持 token/jwt/both 双轨兼容，引入 flask-limiter 速率限制；新增教育（亮色调）与餐饮（暖色调）两套行业主题及配套演示数据。**无数据库结构变更**，新增 2 个依赖（flask-jwt-extended、flask-limiter），覆盖代码 + 装依赖即可升级。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v2.6.3
git pull    # 或下载 v2.6.3 发布包覆盖

# 2. 安装新增依赖
pip install -r requirements.txt

# 3. 启动服务
python run.py
```

### 二、注意事项

- **JWT 密钥**：升级后 `jwt_secret_key` 为空，默认复用 `SECRET_KEY`。建议在后台「系统设置 → API 设置」中配置独立的 JWT 密钥（≥32 字节）以提升安全性。
- **鉴权模式**：默认 `api_auth_mode = both`，即同时支持旧的 `X-API-Token` 和新的 JWT `Authorization: Bearer`，**现有 API 调用不受影响**。如需强制使用 JWT，可在后台将鉴权模式改为 `jwt`。
- **速率限制**：默认开启，登录端点 5 次/分钟、只读 GET 端点 120 次/分钟。如遇误拦截，可在后台关闭限流或调大阈值。
- **新增行业主题**：education（教育/亮色调）、catering（餐饮/暖色调），可在后台「外观 → 主题」中切换，或重新运行 setup 向导生成对应演示数据。
- **旧 Token 鉴权完全保留**：`X-API-Token` 方式在 both/token 模式下继续可用，无需修改现有 API 客户端。

---

## v2.6.1 → v2.6.2 升级（2026-09-11）

v2.6.2 是**质量加固**版本：新增 5 大测试域 79 项测试（RBAC 权限边界 / 插件全生命周期 / Alembic 迁移 / API 契约 / 存储驱动抽象），测试规模 34 → 113 项；`oss_storage` 存储驱动抽象升级（驱动自动发现、`save_bytes` 字节流上传契约、驱动按归属插件门控回退本地）。**无数据库结构变更、无新增依赖**，覆盖代码重启即可。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v2.6.2
git pull    # 或下载 v2.6.2 发布包覆盖

# 2. 无新增依赖，启动服务即可
python run.py
```

### 二、注意事项

- 若自行二开过 `app/utils/storage.py` 的 `register_driver`：签名新增可选参数 `owner_slug`（归属插件 slug，默认 `None` 不受门控），原调用无需修改。
- 若自定义插件注册了存储驱动：建议在 `get_storage_drivers` 返回的驱动上确保 `name` 属性唯一非空（自动发现契约），禁用插件后其驱动自动回退本地。
- `oss_storage` 插件版本升至 1.1.0，配置与数据完全兼容，无需迁移。

---

## v2.6.0 → v2.6.1 升级（2026-09-10）

v2.6.1 是**架构与可维护性**版本：蓝图注册抽离到 `app/blueprints.py`、admin 按 `content/` 与 `system/` 子包重组、新增 `app/services/` 业务逻辑层（article/column/user）、插件启用清单加 60s 缓存。**无数据库结构变更、无新增依赖**，覆盖代码重启即可。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库
# 1. 停服并更新代码到 v2.6.1
git pull    # 或下载 v2.6.1 发布包覆盖

# 2. 无新增依赖，启动服务即可
python run.py
```

### 二、注意事项

- 纯代码重构，endpoint 命名空间（`admin.*`）不变，模板与 URL 不受影响。
- 若自定义了 `app/admin/*.py` 的导入路径，需调整为 `app/admin/content/*.py` 或 `app/admin/system/*.py`。

---

## v2.5.2 → v2.6.0 升级（2026-09-10）

v2.6.0 是**工程化完善**版本：新增发布 Checklist、pytest 测试脚手架 + GitHub Actions CI、统一异常处理、常量治理。**无数据库结构变更**，覆盖代码重启即可。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（常规操作，建议保留）
# 1. 停服并更新代码到 v2.6.0
git pull    # 或下载 v2.6.0 发布包覆盖

# 2. 无新增 Python 依赖，启动服务即可
python run.py
# 或 gunicorn -w 4 -b 0.0.0.0:5000 "wsgi:app"
```

### 二、行为变化与兼容性

| 项目 | v2.5.2 | v2.6.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0007 | 无迁移（0007） | **无变化** |
| 统一异常处理 | 前台 404/500 + Werkzeug 默认 | `app/errors.py` 三协议分发（403/404/500 + JSON/后台/主题） | 后台 403/404 不再显示 Werkzeug 默认英文页 |
| 常量治理 | 散落字面量 | `app/constants.py` 统一命名空间 + CI 门禁 | 代码引用不变（向后兼容重导出） |
| 测试 | 无 | `tests/` + pytest + GitHub Actions CI | 开发流程可选 `pytest` |
| `CMS_VERSION` | `2.5.2` | `2.6.0` | 后台页脚版本号自动更新 |
| 新增依赖 | — | 无（开发依赖 `requirements-dev.txt` 仅本地/CI 用） | — |

### 三、升级后验证

- [ ] 应用启动无异常，后台页脚显示版本号 `2.6.0`
- [ ] 后台 `/admin` 下 403/404 页面为后台风格（不再 Werkzeug 默认英文页）
- [ ] 前台不存在路径 → 主题 404 页；CSRF 拒绝 → 主题 403 页（新增）
- [ ] `/api/v1/` 错误返回 JSON 格式
- [ ] （可选）`pip install -r requirements-dev.txt && pytest` 本地测试全绿
- [ ] （可选）`python scripts/check_constants.py` 零违规

---

## v2.5.x → v2.5.2 升级（2026-09-09）

v2.5.2 新增 **一键翻译插件**、**全站搜索插件内容接入（SearchProvider）**，并将 **插件结构化内容扩展为多语言**（产品规格参数、岗位部门/工作地点/薪资待遇）。**无破坏性变更**——仅执行迁移 `0007` 为两张既有翻译表补列（`product_translations.specs`、`recruit_job_translations.department/location/salary`），不修改任何既有数据；不使用相关功能的站点行为与 v2.5.1 完全一致。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（常规操作，建议保留）
# 1. 停服并更新代码到 v2.5.2
git pull    # 或下载 v2.5.2 发布包覆盖

# 2. 无新增 Python 依赖，启动服务即可（首次启动自动完成迁移 0007）
python run.py
# 或 gunicorn -w 4 -b 0.0.0.0:5000 "wsgi:app"
```

> 首次启动会自动编译核心翻译 `.mo`（修复英文界面文案缺失）并自动执行 Alembic 迁移 `0007`，无需手动运行任何命令。

### 二、行为变化与兼容性

| 项目 | v2.5.x | v2.5.2 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0006 | 0007（两张翻译表补列） | **自动迁移**，不动既有数据 |
| 界面翻译 `.mo` | 需手工 `pybabel compile` | 首次启动自动编译缺失/过期的 `.mo` | 英文界面立即生效 |
| 全站搜索 | 仅文章 | 新增插件内容（产品、招聘岗位） | 需点一次「重建索引」纳入存量内容 |
| 插件多语言 | 标题/简介/正文/SEO | 新增产品规格参数、岗位部门/地点/薪资 | 翻译留空回退默认语言 |
| `CMS_VERSION` | `2.5.1` | `2.5.2` | 后台页脚版本号自动更新 |
| 官方插件版本 | product/recruit `1.0.0` | `1.1.0` | 随核心升级，历史数据无缝保留 |
| 新增依赖 | — | 无 | — |

### 三、升级后可选操作

1. **一键翻译**（新插件）：后台「插件管理」启用「一键翻译」→ 配置服务商与 API 密钥（百度/有道/Google/DeepSeek）→ 编辑内容时在多语言 Tab 点「一键翻译」。
2. **搜索纳入插件内容**：后台「系统设置 → 搜索设置」点一次「重建索引」，存量产品/岗位立即进入全文检索（之后保存/删除/上下架自动同步，不重建也可用，产品保存时会触发增量重建）。
3. **录入结构化字段翻译**：产品编辑页多语言 Tab 可直接编辑该语言规格参数；岗位编辑页可录入英文部门/地点/薪资，留空自动回退默认语言。

### 四、升级后验证清单

- [ ] 应用启动日志出现 Alembic 迁移信息（`0007`）与翻译 `.mo` 编译日志，无报错
- [ ] 后台页脚显示版本号 `2.5.2`
- [ ] 英文界面（`?lang=en`）核心文案正常翻译；前台 `/search?q=无结果&lang=en` 未命中提示为英文
- [ ] 英文状态下搜索产品英文名（如 `CNC`）能命中英文内容
- [ ] 后台插件管理可见「一键翻译」，配置服务商后测试可用
- [ ] 产品编辑页多语言 Tab 出现各语言规格参数编辑器，保存后前台按语言显示
- [ ] 岗位编辑页可录入英文部门/地点/薪资，前台与搜索按语言返回
- [ ] （可选）「重建索引」后索引统计含产品/岗位文档
- [ ] （可选）`flask db current` 显示当前版本为 `0007`

---

## v2.4.x → v2.5.0 升级（2026-09-07）

v2.5.0 引入 **内容级多语言（i18n 2.0）** 和 **Redis 缓存后端 + 服务端 Session** 两大能力。**无破坏性变更**——新增 7 张翻译关联表（迁移 `0005` + `0006`），主表字段不变；未启用 i18n / Redis 的站点行为与 v2.4.2 完全一致。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（常规操作，建议保留）
# 1. 停服并更新代码到 v2.5.0
git pull    # 或下载 v2.5.0 发布包覆盖

# 2. 更新依赖（新增 redis、Flask-Session）
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 3. 执行数据库迁移（新建 7 张翻译表）
flask db upgrade
# 或直接启动应用，create_app 启动时自动执行增量迁移

# 4. 启动服务
python run.py
# 或 gunicorn -w 4 -b 0.0.0.0:5000 "wsgi:app"
```

### 二、行为变化与兼容性

| 项目 | v2.4.x | v2.5.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 0004 | 0005 + 0006（7 张翻译表） | **自动迁移**，主表无变更 |
| 内容多语言 | 界面文案级（Flask-Babel） | 内容级（翻译表 + `t()` 全局函数） | 默认关闭，开启后编辑内容时录入翻译 |
| 缓存后端 | SimpleCache | SimpleCache 或 RedisCache（环境变量驱动） | 未设 `REDIS_URL` 时行为不变 |
| Session 存储 | Cookie | Cookie 或 Redis（环境变量驱动） | 未设 `REDIS_URL` 时行为不变 |
| `CMS_VERSION` | `2.4.2` | `2.5.0` | 后台页脚版本号自动更新 |
| 新增依赖 | — | `redis>=5.0,<6.0`、`Flask-Session>=0.8,<1.0` | `pip install -r requirements.txt` 即可 |

### 三、启用内容级多语言（可选）

1. 进入后台 **系统设置 → 国际化**（权限 `system:settings`）。
2. 开启 i18n 总开关，配置默认语种（如 `zh`）与可用语种清单（如 `zh,en,ja`）。
3. 编辑文章/栏目/碎片/产品/表单/岗位/友情链接时，在「多语言版本」Tab 切换语种录入翻译。
4. 前台模板使用 `{{ t(obj, field) }}` 按当前 locale 取翻译，无翻译时 fallback 默认语言。
5. `slug` 不随语言变化，URL 保持稳定。

> 翻译表设计：主表保留默认语言字段（冗余），翻译表仅存非默认语言。查不到翻译时 fallback 主表默认语言，不会出现空白内容。

### 四、启用 Redis 缓存（可选）

v2.5.0 支持 Redis 作为缓存后端与服务端 Session 存储，适合多实例负载均衡场景。**未启用 Redis 不影响站点正常运行，单机部署零依赖。**

启用方式：

```bash
# 方式一：环境变量（源码部署）
export REDIS_URL=redis://127.0.0.1:6379/0
python run.py

# 方式二：Docker 部署
bash docker/install.sh   # 交互选择启用 Redis，自动写入 .env
docker compose --profile mysql --profile redis up -d
```

应用启动时自动检测 `REDIS_URL`：有值且 Redis 可达 → 启用 RedisCache + 服务端 Session；否则回退 SimpleCache + Cookie Session。后台「系统设置 → Redis 缓存」展示当前运行状态（只读，不提供手动开关）。

> Redis 连接地址格式：`redis://[:password@]host:port/db`，如 `redis://:mypassword@127.0.0.1:6379/0`。

### 五、升级后验证清单

- [ ] 应用启动日志中出现 `Alembic` 迁移信息（`0005` / `0006`），无报错
- [ ] 后台页脚显示版本号 `2.5.0`
- [ ] 前台首页/栏目页/文章页正常访问，内容与升级前一致
- [ ] 后台文章/栏目/碎片编辑页可见「多语言版本」Tab（i18n 开启后）
- [ ] 前台 `?lang=en` 切换语言后内容正确切换（录入翻译后）
- [ ] 后台「系统设置 → Redis 缓存」页面可访问，状态展示正确
- [ ] （可选）设置 `REDIS_URL` 后重启，后台 Redis 状态页显示「已启用」
- [ ] （可选）`flask db current` 显示当前版本为最新 revision（`0006`）

---

## v2.3.x → v2.4.0 升级（2026-09-04）

v2.4.0 引入 **Alembic 数据库迁移框架**、**全文搜索引擎**、**Docker 容器化**、**对象存储 OSS 插件** 四大能力。**旧站覆盖代码后首次启动自动 stamp baseline 并执行增量迁移，无需手动运行任何脚本**；全文搜索默认 Whoosh（零外部依赖），首次使用前自动回退 SQL LIKE 保证可用性；**文件存储默认仍为本地磁盘，对象存储插件升级后自动启用但不配凭证不产生任何云端调用，零行为变化**。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（常规操作，建议保留）
# 1. 停服并更新代码到 v2.4.0
git fetch && git checkout v2.4.0    # 或下载 v2.4.0 发布包覆盖

# 2. 更新依赖（新增 Flask-Migrate、Whoosh、jieba；生产环境另装 requirements-prod.txt）
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
# 生产部署（Docker/gunicorn）还需：
pip install -r requirements-prod.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 3. 启动服务（首次启动自动完成 Alembic 迁移，无需手动操作）
.venv/bin/python run.py
# 或 gunicorn -w 4 -b 0.0.0.0:5000 "wsgi:app"
```

> 若从 v1.1/v2.0/v2.1.x 升级到 v2.4.0：先按本文后半部分运行 `scripts/upgrade_v2.py` 完成 v2.0 结构迁移，再覆盖到 v2.4.0 代码；首次启动同样会自动 stamp Alembic baseline。

### 二、自动迁移说明

应用工厂 `create_app()` 启动时按以下顺序自动处理数据库 schema：

1. **检测旧库**：若数据库中存在核心表（`users`、`articles` 等）但**不存在 `alembic_version` 表**，判定为旧站升级，自动执行 `flask db stamp head`（标记 baseline 为 `0001`，对应 v2.3.0 完整 schema）。
2. **执行增量迁移**：`flask db upgrade` 依次执行 `0002`（新建 `search_index` 元数据表）、`0003`（幂等插入 6 个搜索设置默认值，已存在的键跳过，兼容 MySQL 不支持 `INSERT OR IGNORE` 语法）、`0004`（给 `uploaded_files` 增加 `storage` 列并幂等写入 `storage_driver=local` 设置，默认值 `local` 保证历史文件归属正确）。
3. **新装站点**：初始化向导完成后首次启动会执行 `flask db stamp head` + `flask db upgrade`，把 `db.create_all()` 建出的表纳入 Alembic 版本管理。

迁移日志会写入应用日志（`INFO` 级别），迁移失败时启动中止并打印详细错误。

### 三、行为变化与兼容性

| 项目 | v2.3.x | v2.4.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | 由 `db.create_all()` 建 | 由 Alembic 迁移管理 | **自动迁移**，无需手动操作 |
| 前台 `/search` 路由 | SQL LIKE 模糊查询 | 优先 Whoosh 索引，故障回退 SQL LIKE | 未建索引前自动回退，不影响可用性 |
| 文章保存/删除 | 仅清缓存 | 同时更新搜索索引 | 索引更新独立于缓存开关 |
| 文件上传存储 | 直接写本地磁盘 | 走存储抽象层，默认本地驱动 | **本地行为不变**；切云端才产生云调用 |
| 官方插件 | 5 个 | 6 个（新增 `oss_storage`，自动启用一次） | 仅增加后台菜单，不配置不产生云端调用 |
| `CMS_VERSION` | `2.3.0` | `2.4.0` | 后台页脚版本号自动更新 |
| 新增依赖 | — | `Flask-Migrate`、`Whoosh`、`jieba` | `pip install -r requirements.txt` 即可 |
| 云 SDK（可选） | — | `oss2` / `cos-python-sdk-v5` / `qiniu` | **仅使用对应云存储时才需安装**，不装不影响任何现有功能 |
| 生产部署 | gunicorn 可选 | gunicorn + gevent（`requirements-prod.txt`） | 仅 Docker/生产部署需要，开发环境可选 |

### 四、全文搜索初始化

升级后前台 `/search` 在未建索引前自动走 SQL LIKE，**不影响搜索可用性**。如需启用 Whoosh 全文索引获得更好性能与相关度排序：

1. 进入后台 **系统设置 → 搜索设置**（权限 `system:settings`）。
2. 确认引擎选择为 `whoosh`（默认），点击 **「重建索引」** 按钮，系统会遍历全部已发布文章写入 `instance/search_index/` 索引。
3. 重建完成后，前台搜索结果按相关度排序，并支持关键词高亮（6 套主题搜索模板已内置 `|highlight(keyword)` 过滤器）。

> 大型站点（文章数 > 10000）重建索引可能耗时较长，建议在低峰期执行；也可切换为 Meilisearch 后端获得更高性能。

### 五、对象存储（可选）

v2.4.0 新增官方内置插件 `oss_storage`，支持**阿里云 OSS / 腾讯云 COS / 七牛云 Kodo**。升级后插件自动启用一次，但存储驱动保持 `local`（本地磁盘），**不配凭证不会产生任何云端调用**，不上云的站点无需任何操作。

如需切换到云端对象存储：

```bash
# 1. 安装对应云厂商 SDK（按需安装，均为可选依赖）
pip install oss2 -i https://pypi.tuna.tsinghua.edu.cn/simple                          # 阿里云 OSS
pip install cos-python-sdk-v5 -i https://pypi.tuna.tsinghua.edu.cn/simple            # 腾讯云 COS
pip install qiniu -i https://pypi.tuna.tsinghua.edu.cn/simple                        # 七牛云 Kodo
```

2. 在云厂商控制台创建 Bucket（建议设为**私有读写 + CDN 回源**或公共读，地域就近选择），并在 **RAM / 访问管理**中创建**子账号**，仅授予目标 Bucket 的读写权限（不要使用主账号 AK）。
3. 进入后台 **系统设置 → 对象存储**（权限 `oss_storage:manage`），选择云厂商、填写 Endpoint / Region / Bucket / AK / SK（七牛还需绑定 CDN 域名），点击「连接测试」通过后保存。
4. 切换驱动后**新上传的文件**直接入云；历史本地文件可在同一页面点击「本地文件迁移到云端」：先预览（待传文件数、磁盘缺失数、内容引用链接数），再一键执行——文件逐个上传（已存在自动跳过，可中断重入），文章正文/封面、碎片、自定义字段、站点 Logo 等内容中的 `/static/uploads/` 链接自动改写为云域名。**本地原文件保留不删**，确认无问题后可自行清理。

注意事项：

- **禁用插件**会自动把存储驱动重置回本地（后续上传回到本地磁盘，历史云端文件 URL 不受影响）。
- **备份恢复**功能上传的备份包强制存本地磁盘，不进云端。
- Docker 部署如需云 SDK，可基于官方镜像自行构建：在 Dockerfile 中追加 `RUN pip install oss2`（或其他两家 SDK）。

### 六、Docker 部署（可选）

v2.4.0 新增 Docker 容器化部署方案，适合新站点或迁移到容器环境：

```bash
# 1. 配置环境变量
cp docker/.env.example .env
# 编辑 .env 修改 ZHYCMS_SECRET_KEY 和数据库密码

# 2. 启动（MySQL，推荐生产）
docker compose --profile mysql up -d

# 或启动（PostgreSQL）
docker compose --profile postgres up -d

# 3. 访问 http://localhost:5000 完成初始化向导
```

容器启动时 entrypoint.sh 自动执行：数据库迁移（`flask db upgrade`）→ 恢复演示图片 → 编译 i18n 翻译 → 启动 gunicorn。`/healthz` 端点供 docker compose healthcheck 与负载均衡探针使用。

> 现有裸机部署的站点无需迁移到 Docker，v2.4.0 代码在裸机环境同样正常运行。

### 七、升级后验证清单

- [ ] 应用启动日志中出现 `Alembic` 迁移信息（`stamp` 或 `upgrade`），无报错
- [ ] 后台页脚显示版本号 `2.4.0`
- [ ] 前台 `/search` 搜索功能正常（未建索引前走 SQL LIKE，建索引后走 Whoosh）
- [ ] 文章保存/删除后再次搜索能命中最新内容（索引自动更新）
- [ ] 后台「系统设置 → 搜索设置」页可访问，点击「重建索引」后索引统计正常
- [ ] 上传文章配图/附件正常、图片可访问（本地存储行为与升级前一致）
- [ ] 后台「系统设置 → 对象存储」页可访问，驱动显示为「本地存储」
- [ ] （可选）切换云端驱动：配置凭证 → 连接测试通过 → 保存 → 新上传文件 URL 为云域名
- [ ] （可选）Docker 部署：`docker compose --profile mysql up -d` 后 `curl http://localhost:5000/healthz` 返回 `{"status":"ok"}`
- [ ] （可选）`flask db current` 显示当前版本为最新 revision（`0004`）

---

## v2.2.x → v2.3.0 升级（2026-09-01）

v2.3.0 新增国际化（Flask-Babel）、第三方统计代码插件，并将**自定义表单由核心功能转为官方内置插件**。**无数据库结构变更，v2.2.x 直接覆盖代码即可升级**，无需运行迁移脚本。

### 一、升级步骤

```bash
# 0. 备份站点目录与数据库（常规操作，建议保留）
# 1. 停服并更新代码到 v2.3.0
git fetch && git checkout v2.3.0    # 或下载 v2.3.0 发布包覆盖

# 2. 更新依赖（新增 Flask-Babel）
pip install -r requirements.txt

# 3. 编译翻译文件（国际化英文界面需要；不编译也不影响中文默认行为）
pybabel compile -d app/translations

# 4. 启动服务
```

> `.mo` 编译产物不入版本库（已加入 `.gitignore`），部署时需执行一次 `pybabel compile -d app/translations`；若未安装 pybabel，`pip install Babel` 即可。

### 二、行为变化与兼容性

| 项目 | v2.2.x | v2.3.0 | 升级影响 |
| --- | --- | --- | --- |
| 数据库结构 | — | 无变更 | 无 |
| 表单后台管理 | 核心路由 `/<admin>/forms` | 插件路由，**路径不变** | 无（首次启动自动启用表单插件一次） |
| 表单前台提交 | `/form/<slug>` | **路径不变** | 无 |
| 表单数据表 | `forms` / `form_fields` / `form_submissions` / `form_submission_values` | **表名不变** | 旧表单数据、提交记录、历史审计日志无缝保留 |
| 表单通知配置 | `form_notify_*` / `notify_email_*` / `notify_wework_*` 设置键 | **设置键不变** | 邮件/企业微信通知配置无缝保留 |
| 国际化 | 不存在 | 默认**关闭**（`i18n_enable=0`） | 关闭时全站按中文渲染，与 v2.2.0 行为完全一致 |
| 新增依赖 | — | `Flask-Babel>=4.0,<5.0` | `pip install -r requirements.txt` 即可 |

### 三、自动迁移说明

- **老站升级**：v2.2.x 升级后**首次启动自动启用表单插件一次**（`form_plugin_migrated` Setting 标记门控），表单菜单、前台提交、通知立即恢复可用；之后可在「插件管理」随时禁用。
- **新装站点**：初始化向导写入迁移标记，表单插件按向导勾选状态启用。

### 四、升级后验证清单

- [ ] 后台侧边栏可见「自定义表单」菜单（插件注册，图标正常），进入 `/forms` 列表页正常
- [ ] 旧表单数据与提交记录完整保留，导出 Excel 正常
- [ ] 前台访问 `/form/<slug>` 提交一条测试表单，通知渠道（如已配置）正常推送
- [ ] 审计日志中历史表单操作记录正常显示（模块翻译无异常）
- [ ] 插件管理页可见 `form`、`analytics` 两个内置插件，状态正常无「加载失败」标红
- [ ] （可选）启用统计代码插件，粘贴百度统计/GA 代码，前台查看源码确认注入 `</head>` 前
- [ ] （可选）「系统设置 → 国际化」开启 i18n 并添加英文，验证后台顶栏与前台语言切换器；中文站点保持关闭即可

---

## zhycms v1.1 → v2.0 升级迁移指南

本指南帮助运行 v1.1（及更早 1.x）版本的站点安全升级到 **v2.0**。v2.0 新增了 RBAC 权限、审计日志、内容工作流、备份恢复、登录安全加固、上传安全、表单消息通知、SEO 与站点性能八大模块，涉及**新建 9 张数据表、旧表补 12 列、新增 4 个依赖与一批新配置项**，请完整阅读本文后再操作。

---

## 一、升级前必读：四个关键变化

### 1. 用户权限语义变化（最重要）

v1.1 中 `users.is_super` 默认为 `True`，**所有用户都是超级管理员**；v2.0 中默认改为 `False`，并引入角色权限体系（预设 4 个角色：超级管理员、内容审核员、内容编辑、只读查看员）。

- **升级不会改动任何用户的 `is_super` 值**：v1.1 已创建的用户升级后仍拥有全部权限。
- 升级完成、登录后台后，请立即进入 **用户权限 → 用户列表** 审查：非管理员账号应将「超级管理员」关闭，并为其分配合适角色（如「内容编辑」）。
- 升级后新建的用户默认无任何权限，必须显式绑定角色才能操作后台。

### 2. 文章状态从开关升级为工作流

v1.1 文章只有 `is_enabled` 启用/停用开关；v2.0 引入 `status` 工作流状态（草稿 draft → 待审核 pending → 已发布 published / 已驳回 rejected）。

- 迁移时自动回填：`is_enabled=1 → published`，`is_enabled=0 → draft`（前台展示效果与 v1.1 完全一致）。
- `is_enabled` 字段保留并与 status 同步维护，旧的自定义模板/查询不受影响。
- 升级后新建文章默认为**草稿**；无发布权限的用户提交后进入待审核。

### 3. 登录安全机制默认启用

- 连续失败 5 次（可配置）账号自动锁定 10 分钟（可配置）。
- 登录页增加图形验证码（所有版本用户均需输入）。
- 异地 IP 登录会展示一次性提醒横幅。
- 升级前若存在被暴力尝试的弱密码账号，建议升级时一并修改密码。

### 4. 上传行为变化（仅影响新上传）

后缀 + MIME 双重校验、SHA-256 去重、图片压缩与缩略图**默认开启**，已有文件不受影响；伪装成图片的脚本文件将无法再上传。

---

## 二、兼容性说明

| 项目 | v1.1 | v2.0 | 升级影响 |
| --- | --- | --- | --- |
| Python | 3.9+ | 3.9+ | 无 |
| SQLite / MySQL / PostgreSQL | 支持 | 支持 | 无（迁移脚本三种库通用） |
| Flask / Werkzeug | 3.0.3+ | 3.0.3+ | 无 |
| 已有主题模板 | — | 兼容 | 列表模板分页链接建议改用 `frontend_pager_url`（可选，见下文第五节） |
| 已有自定义字段/表单/碎片 | — | 兼容 | 无 |
| `instance/db_config.json` | — | 兼容 | 无需改动 |
| `instance/admin_config.json` | — | 兼容 | 无需改动（后台前缀修改 v2.0 起即时生效） |
| 环境变量前缀 | `ZHOCMS_*` | `ZHYCMS_*`（v2.1 起统一，与项目名一致） | 旧前缀仍被识别（自动回退），**建议将部署脚本/systemd 配置中的 `ZHOCMS_ENV`、`ZHOCMS_SECRET_KEY`、`ZHOCMS_DB_URI` 改为新前缀 `ZHYCMS_*`**，未来版本将移除旧前缀支持 |

**新增依赖 4 个**（`requirements.txt`）：`Flask-Caching`（页面缓存）、`APScheduler`（计划任务）、`requests`（企业微信通知）、`python-magic`（MIME 校验，Linux 需系统库 `libmagic`：Debian/Ubuntu `apt install libmagic1`，CentOS `yum install file-libs`；Windows 建议 `pip install python-magic-bin`）。

---

## 三、升级步骤（推荐：自动迁移脚本）

### 第 0 步：备份（必做）

- 备份整个站点目录与数据库（v1.1 可用 `mysqldump`，SQLite 直接复制 `instance/zhycms.db`）。
- v2.0 起可在后台「备份运维」中一键备份，但**本次升级的备份必须在升级前完成**。

### 第 1 步：停服并更新代码

```bash
# 停止运行中的服务（gunicorn/systemd 等）
cd /path/to/zhycms
git fetch && git checkout v2.0     # 或下载 v2.0 发布包覆盖
```

### 第 2 步：更新依赖

```bash
source .venv/bin/activate
pip install -r requirements.txt
# Debian/Ubuntu 需补系统库（python-magic 依赖）：
sudo apt install -y libmagic1
```

### 第 3 步：执行迁移脚本（幂等，可重复运行）

```bash
# 使用 instance/db_config.json 中配置的数据库
.venv/bin/python scripts/upgrade_v2.py

# 或显式指定数据库 URI（v2.1 起前缀统一为 ZHYCMS_，旧前缀 ZHOCMS_ 仍兼容）
ZHYCMS_DB_URI='mysql+pymysql://user:pass@127.0.0.1:3306/zhycms?charset=utf8mb4' \
    .venv/bin/python scripts/upgrade_v2.py
```

脚本会依次完成（全部幂等，中断后重跑安全）：

1. 创建 9 张新表（roles、permissions、role_permissions、user_roles、user_column_permissions、audit_logs、article_versions、backup_records、uploaded_files）；
2. 为旧表补列：`users` +4 列（is_active_flag、login_fail_count、locked_until、last_login_city）、`articles` +6 列（status、reject_reason、reviewed_by、reviewed_at、created_by、updated_by）、`login_logs` +2 列（user_id、city）；
3. **回填 `articles.status`**（按 is_enabled 映射，通过 `schema_migrations` 版本记录保证只执行一次，重跑不会覆盖运行期数据）；
4. 创建 `articles.status` 索引；
5. 初始化 RBAC 预设角色与权限点；
6. 输出自检报告（列/表/数据分布/角色数量）。

> **注意**：仅启动程序无法正确完成迁移——`db.create_all()` 只建新表、不会给旧表加列；而 `ALTER ADD COLUMN ... DEFAULT` 会把旧行全部填默认值，若不执行脚本的数据回填步骤，原本隐藏的文章会被错误公开。请务必运行本脚本。

### 第 4 步：启动服务并核对自检报告

```bash
.venv/bin/python run.py          # 开发模式
# 或 gunicorn -w 4 -b 0.0.0.0:5000 "run:app"
```

---

## 四、手工迁移（不使用脚本时）

若受环境限制无法运行脚本，可按顺序手工执行以下 SQL（**MySQL 示例**；SQLite 将 `TINYINT(1)` 换成 `INTEGER`、其余相同），然后启动一次服务让 `create_all` 建新表：

```sql
-- 1. 旧表补列（逐条执行，若列已存在会报 1060 错误，跳过即可）
ALTER TABLE users     ADD COLUMN is_active_flag   TINYINT(1)  NOT NULL DEFAULT 1;
ALTER TABLE users     ADD COLUMN login_fail_count INT         NOT NULL DEFAULT 0;
ALTER TABLE users     ADD COLUMN locked_until     DATETIME    NULL;
ALTER TABLE users     ADD COLUMN last_login_city  VARCHAR(64) NULL;

ALTER TABLE articles  ADD COLUMN status        VARCHAR(16) NOT NULL DEFAULT 'published';
ALTER TABLE articles  ADD COLUMN reject_reason VARCHAR(500) NULL;
ALTER TABLE articles  ADD COLUMN reviewed_by   INT NULL;
ALTER TABLE articles  ADD COLUMN reviewed_at   DATETIME NULL;
ALTER TABLE articles  ADD COLUMN created_by    INT NULL;
ALTER TABLE articles  ADD COLUMN updated_by    INT NULL;

ALTER TABLE login_logs ADD COLUMN user_id INT NULL;
ALTER TABLE login_logs ADD COLUMN city    VARCHAR(64) NULL;

-- 2. 数据回填（必须在补列后立即执行！）
CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(32) PRIMARY KEY, applied_at DATETIME);
UPDATE articles SET status = CASE WHEN is_enabled = 1
    THEN 'published' ELSE 'draft' END;
INSERT INTO schema_migrations (version, applied_at) VALUES ('v2.0_articles_status', NOW());

-- 3. 状态索引
CREATE INDEX ix_articles_status ON articles(status);
-- 4. 新表由首次启动的 db.create_all() 自动创建，预设角色自动初始化
```

**警告**：第 2 步不可省略，也不可重复执行（重跑会把运行期已修改的文章状态覆盖回去）；脚本方式通过版本记录规避了该风险，推荐使用脚本。

---

## 五、升级后验证清单

- [ ] 访问首页/栏目页/文章页正常，原本隐藏的文章（is_enabled=0）**仍然不可见**
- [ ] 后台用原账号登录正常（需输入图形验证码）
- [ ] 连续输错 5 次密码后账号被锁定，10 分钟后自动解锁
- [ ] **用户权限 → 用户列表**：审查 is_super 用户，关闭非管理员的超管标志并分配角色
- [ ] 用户权限 → 角色与权限：可见 4 个预设角色与权限点
- [ ] 新建一篇文章：默认为草稿，能提交审核/发布
- [ ] 文章编辑页有「版本历史」；修改文章后前台刷新立即更新（缓存自动清理）
- [ ] 上传一张 JPG：生成缩略图且体积缩小；上传伪装 .jpg 的脚本文件被拒绝
- [ ] 系统设置 → 后台安全：修改后台前缀，**无需重启**新前缀立即生效
- [ ] 系统设置 → SEO 高级：开启伪静态后 `/栏目slug.html`、`/栏目slug-2.html`、`/文章id.html` 均可访问，分页链接自动变为伪静态格式
- [ ] 系统设置 → 消息通知：配置 SMTP 后提交一条测试表单可收到邮件
- [ ] 备份运维 → 备份列表：执行一次 MySQL 备份并下载验证
- [ ] 自定义主题的列表模板：分页链接建议替换为 `frontend_pager_url(column, page)`（不替换也可正常工作，但无法享受伪静态分页）：

```jinja
<a href="{{ frontend_pager_url(column, pagination.prev_num or 1) }}">&laquo; 上一页</a>
{% for p in pagination.iter_pages() %}
  <a href="{{ frontend_pager_url(column, p) }}">{{ p }}</a>
{% endfor %}
```

---

## 六、回滚方案

升级失败或需要回退时：

1. 停止服务；
2. 恢复第 0 步备份的代码目录与数据库（v2.0 新增的表/列留在库中不影响 v1.1 运行，v1.1 代码不感知这些结构；也可用备份直接还原）；
3. 重启服务，确认站点恢复 v1.1 行为。

> 由于迁移不删除任何既有数据、不修改任何业务数据（除 articles.status 回填外），且 v1.1 结构是 v2.0 的子集，多数情况下**直接用 v1.1 代码启动即可回滚**。

---

## 七、附录：v2.0 结构变更明细

**新增数据表（9）**：`roles`、`permissions`、`role_permissions`、`user_roles`、`user_column_permissions`、`audit_logs`、`article_versions`、`backup_records`、`uploaded_files`；另建迁移记录表 `schema_migrations`。

**旧表新增列（12）**：

| 表 | 列 | 类型 | 说明 |
| --- | --- | --- | --- |
| users | is_active_flag | BOOLEAN NOT NULL DEFAULT 1 | 账号启用/禁用 |
| users | login_fail_count | INTEGER NOT NULL DEFAULT 0 | 连续登录失败次数 |
| users | locked_until | DATETIME NULL | 锁定截止时间 |
| users | last_login_city | VARCHAR(64) NULL | 上次登录城市（异地提醒） |
| articles | status | VARCHAR(16) NOT NULL DEFAULT 'published' | 工作流状态 |
| articles | reject_reason | VARCHAR(500) NULL | 最近驳回原因 |
| articles | reviewed_by / reviewed_at | INT / DATETIME NULL | 最近审核人与时间 |
| articles | created_by / updated_by | INT NULL | 创建人/最近编辑人 |
| login_logs | user_id | INT NULL | 关联用户 |
| login_logs | city | VARCHAR(64) NULL | 登录 IP 归属地 |

**新增配置项**（存于 `Setting.DEFAULTS`，旧库无需插入数据，自动生效默认值）：登录安全（login_max_fail/login_lock_minutes/login_abnormal_city_alert）、上传安全（upload_enable_mime_check/upload_enable_dedup/upload_image_*）、消息通知（form_notify_enable/form_notify_channels/notify_email_*/notify_wework_*）、SEO（seo_rewrite_enable/seo_sitemap_*/seo_robots_custom/seo_image_alt_default）、页面缓存（cache_enable/cache_ttl_*）。

**新增依赖（4）**：Flask-Caching、APScheduler、requests、python-magic（系统依赖 libmagic）。

---

如遇问题，请优先运行 `scripts/upgrade_v2.py` 查看自检报告，或提交 Issue 附带脚本完整输出。
