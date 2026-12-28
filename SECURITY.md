# 安全策略（Security）

## 支持的版本

| 版本 | 支持状态 | 说明 |
| --- | --- | --- |
| 3.4.x | ✅ 完整支持 | 当前发布线，**最新版本 v3.4.1**（部署安全与测试稳定性修复：可选反向代理头解析、多 worker 与共享缓存互斥、compose 数据库口令强制校验、依赖锁文件哈希安装、文章列表复合索引迁移 `0022`、sitemap 文章优先级修正迁移 `0023`） |
| 3.3.x | ✅ 安全修复 | 上一发布线（最新 v3.3.7）；缺少 v3.4.0 的前端双栈与兼容层，建议升级至 3.4.x |
| 3.2.x | ✅ 安全修复 | 上一发布线；3.2.12 之前缺少 v3.3.0 的缓存前缀修复（清缓存可误删会话），建议升级至 3.3.x |
| 3.1.x | ⚠️ 仅严重漏洞 | 历史发布线（安全加固至 v3.1.10）；缺少 v3.2.x 起的修复，建议升级至 3.3.x |
| 3.0.x | ⚠️ 仅严重漏洞 | 缺少 v3.1.8–v3.1.10 的安全专项修复，建议升级至 3.2.x |
| 2.6.x | ⚠️ 仅严重漏洞 | 缺少 v3.1.x 系列安全修复，建议升级至 3.2.x |
| 2.5.x | ⚠️ 仅严重漏洞 | 缺少 v3.1.x 系列安全修复，建议升级至 3.2.x |
| 2.4.x | ⚠️ 仅严重漏洞 | 曾为安全加固线，但缺少后续 SSTI/RCE/SSRF 等修复，建议升级至 3.2.x |
| 2.3.x | ⚠️ 仅严重漏洞 | 建议升级至 3.2.x |
| 2.0.x ~ 2.2.x | ⚠️ 仅严重漏洞 | 建议升级至 3.2.x |
| 1.x 及更早 | ❌ 不再支持 | 自 v2.0 起包含登录安全加固/上传校验/RBAC 等安全模块，请尽快升级 |

> v3.1.8–v3.1.10 集中修复了模板 SSTI、插件包 RCE、敏感凭证明文、SSRF、JWT 吊销、SQL LIKE 注入等漏洞。早于 v3.1.8 的版本不具备这些防护，不再视为完整支持。

> **维护模式说明**：项目处于低频维护模式，上表“完整支持 / 安全修复”仅表示维护者会**尽力**处理该发布线的严重安全问题，不构成时限承诺或 SLA，详见下文「响应承诺」。

## 报告漏洞

**请勿通过公开 Issue 报告安全漏洞。**

推荐方式（按优先级）：

1. **GitHub 私密安全报告**：仓库页 → Security → Report a vulnerability（[直达链接](https://github.com/pollybird/zhycms/security/advisories/new)）；
2. **GitCode Issues**：[新建 Issue 直达链接](https://gitcode.com/pollybird/ZhyCMS/issues/new)，请勿在公开 Issue 中披露漏洞细节，提交后通过私信联系维护者补充复现信息；
3. Gitee 仓库通过 Issue 私密模块或联系维护者（维护者主页：[pollybird](https://gitee.com/pollybird)）。

报告请尽量包含：

- 漏洞类型（如 XSS / SQL 注入 / 越权 / 文件上传绕过 / 会话固定）；
- 影响版本与部署形态（SQLite / MySQL、开发 / 生产）；
- 复现步骤（PoC 代码、请求报文、截图）；
- 建议的缓解措施（如有）。

## 响应承诺（Best-effort / 尽力而为）

本项目采用低频维护模式，安全响应为**尽力而为（best-effort）**，不提供商业支持，也不承诺固定响应时限或 SLA：

- **受理范围**：影响明确、可复现的安全问题，优先处理严重漏洞（远程代码执行、认证绕过、越权读写、敏感信息泄露等）；
- **确认与结论**：维护者会在力所能及的范围内尽快人工确认，但不承诺在固定天数内确认、给出结论或提供修复时间表；进度取决于漏洞严重程度、可复现性与维护者可支配时间；
- **披露方式**：修复发布后在 `CHANGELOG.md` 与对应 Release 中说明，未公开细节在补丁版本发布后展开；
- **临时缓解**：若漏洞严重且短期无法修复，会尽量在 Issue 或 Release 中给出缓解建议（配置调整、WAF 规则、关闭相关功能等）；
- **不在承诺范围**：经过二次修改的代码、第三方/社区插件、非官方镜像与已停止支持的版本，不承诺响应；
- **致谢**：报告者可选择被列入致谢名单。

> 需要固定 SLA、长期支持或合规兜底，建议 **Fork 后自行维护**，或寻求商业支持与安全服务商协助。

## 安全设计要点（供渗透测试与自查参考）

- **登录防暴破**：密码错误计数锁定（默认 5 次 / 10 分钟，可配置）、图形验证码、锁定先于密码比对。
- **后台短信二次验证（v3.4.0，可选）**：启用内置插件 `admin_sms_2fa` 并为管理员绑定手机号后，密码校验通过还需短信验证码（6 位、HMAC 哈希存储，有效期 / 发送频控 / 单码失败上限可配置）；未通过验证不建立后台登录态，未绑定账号按「跳过验证 / 禁止登录」策略处理。
- **后台入口**：地址前缀可自定义（默认 `/admin`），保存后即时生效、旧地址立即 404；配置文件 `instance/admin_config.json` 权限 600。
- **上传安全**：MIME + 后缀双重校验，危险内容硬匹配（`<?php` / `#!` / ELF 头）直接拒绝；图片后缀强制内容为 `image/*`；SHA-256 内容去重。
- **审计日志**：后台操作全留痕，详情渲染全程 HTML 转义；v3.2.6 起审计日志与登录日志仅超级管理员、站点管理员可见，站点管理员只能查看自己 `site_admin` 授权站点的记录（列表、筛选、导出、清理、仪表盘同步过滤），内容审核员与只读查看员已移除该权限；登录日志新增 `site_id`（迁移 `0016`），存量记录 `site_id` 为 NULL 仅超管可见。
- **会话密钥（v2.4.1 修复 CWE-798；v3.3.7 增加强度校验）**：不再使用源码中硬编码的默认密钥。优先级为 环境变量 `ZHYCMS_SECRET_KEY` > `instance/secret_key` 持久化文件 > 首次启动自动生成 `secrets.token_hex(32)` 并落盘（权限 600）。**部署时仍强烈建议显式设置 `ZHYCMS_SECRET_KEY` 环境变量**（旧前缀 `ZHOCMS_SECRET_KEY` 仅兼容保留）。v3.3.7 起启动时强制校验强度：长度 ≥32 位、不命中 `changeme` / `your-secret` / 测试固定值等弱值、唯一字符数 ≥10；环境变量显式配置的弱密钥直接拒绝启动（fail-closed），`instance/secret_key` 中的存量弱值会重新生成并告警（既有会话失效），testing 环境豁免。
- **会话 Cookie**：`HttpOnly` 始终启用；显式设置 `SameSite=Lax`；生产环境（`ProductionConfig`）启用 `Secure`，仅通过 HTTPS 传输。
- **Redis 服务端 Session（v2.5.0）**：设置环境变量 `REDIS_URL` 后，Session 从客户端 Cookie 迁移到 Redis 服务端存储，降低 XSS 窃取 Session 的风险，并支持多实例负载均衡。Redis 连接建议配置密码（`redis://:password@host:port/db`），生产环境建议 Redis 仅监听内网或通过防火墙限制访问。未配置 `REDIS_URL` 时回退 Cookie Session，行为与 v2.4.x 一致。
- **重定向校验**：登录与语种切换的 `next` 参数仅允许站内相对路径，拒绝协议相对 URL（`//evil.com`），杜绝开放重定向钓鱼。
- **CSRF 防护**：双机制纵深防御——(1) 会话 Cookie 显式 `SameSite=Lax`（v2.4.1）；(2) `before_request` 对所有 Cookie 鉴权的 POST/PUT/PATCH/DELETE 做 Origin/Referer 同源校验，跨站来源直接 403（v2.4.2）。REST API（`/api/`，X-API-Token 头鉴权，不依赖 Cookie）豁免；无 Origin/Referer 的非浏览器客户端（curl/SDK）放行。覆盖旧浏览器（不识别 SameSite）与同站子域名攻击场景。
- **输出转义**：搜索高亮过滤器先对原文与关键词做 HTML 转义再包裹 `<mark>`（v2.4.1）；v2.4.2 进一步把页脚版权、关站提示、表单说明、招聘岗位描述等**纯文本录入字段**的 `|safe` 全部移除（19 处模板），后台文本框内容一律自动 HTML 转义。富文本字段（文章正文、单页内容、richtext 自定义字段）为 CMS 设计的 HTML 内容，经受控编辑器录入。
- **数据导出**：表单导出 Excel 对公式注入字符（`= + - @` 等）前置单引号转义（CWE-1236）。
- **备份恢复**：上传的备份文件直接落盘到 `instance/backups`（非 Web 可访问目录），恢复完成后立即删除，不残留可被匿名下载的副本（CWE-552）。
- **安全响应头**：全站 `after_request` 统一注入 `X-Frame-Options: SAMEORIGIN`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: strict-origin-when-cross-origin`、`Content-Security-Policy`（含 `frame-ancestors 'self'`）。
- **调试模式**：`run.py` 的 `debug` 跟随配置类，不再硬编码 `True`；生产环境使用 `ZHYCMS_ENV=production` 或 gunicorn 启动。
- **权限**：RBAC 逐接口校验（视图装饰器 + 菜单逐项过滤），栏目级授权优先于全局角色；v3.2.3 起角色支持站点维度，`has_permission()` 按 `site_id` 求值，站点管理员仅限授权站点。
- **页面构建器（v3.0.0）**：编辑/发布/回滚全部后台端点受 RBAC 权限点门控（`builder:manage` / `builder:publish`）并写审计日志；预览页 `/admin/builder/preview/<id>` 仅登录后可访问，不产生可匿名访问的渲染端点；布局 JSON 服务端 allowlist 校验（组件类型/props 白名单/深度 ≤ 8/节点 ≤ 300/体积 ≤ 256KB），非法输入返回 400，拒绝存储与渲染；富文本组件复用 CKEditor5 受控录入，纯文本 props 服务端转义；组件图片/图标上传复用统一上传校验（MIME + 后缀 + 内容嗅探）；插件贡献的布局片段在插件启用前经同一套校验，非法片段拒绝启用；插件卸载前扫描布局引用，防止残留悬空组件；`<style>` 全局样式经服务端白名单键生成，不接受任意 CSS 注入。
- **第三方主题上传（v3.0.0）**：主题包内 `builder/<scope>.json` 上传时按同一套布局校验，非法整包拒绝；默认布局文件解析带 slug 正则 + realpath 防护，杜绝路径穿越读取任意文件。
- **表单输入保护（v3.1.2 M1）**：文章/栏目/碎片/搜索/分页等表单参数全部经 `safe_int()` 安全转换，非数字输入回退默认值而非 500；`page`/`limit`/`per_page` 同步加 `max(1, ...)` 拒负数。
- **上传子目录白名单（v3.1.2 M2）**：`save_upload_file` 与 `/admin/upload` 入口对 `sub_dir/type` 参数做双层校验（白名单 `common/image/file/avatar/editor/article/theme/site/column/fragment` + 段格式正则），任一 `../` 或绝对路径均回退到 `common`，杜绝路径穿越到任意目录写文件。
- **CKEditorFuncNum 反射型 XSS（v3.1.2 M3）**：富文本上传回调的 `CKEditorFuncNum` 仅接受 `^\d{1,6}$`，非法 400；`file_url`/`err` 经 `html.escape(..., quote=True)` 后再拼入 `<script>` 字符串。
- **SVG 上传管控（v3.1.2 M4）**：默认 `upload_allow_svg=off`，开启后做内容嗅探（拒绝 `<script>`/`onload=`/`onclick=`/`href="javascript:"`/`<foreignObject>`/`onerror=`/`onmouseover=`）+ 512KB 大小上限；`.svg` 静态响应强制 `Content-Type: image/svg+xml` + `nosniff` + `CSP: sandbox; default-src 'none'`，兜底防护存量 SVG。
- **登录验证码一次性消费（v3.1.2 M5）**：登录提交后**无论密码比对结果**先 `session.pop('captcha', None)`，杜绝同码复用枚举密码。
- **设置读取请求级缓存（v3.1.3 M7）**：`Setting.get()` 请求内整表缓存、`set()` 写后失效，消除渲染链路逐键 SQL；缓存仅存活于单请求，多 worker 无一致性问题。
- **浏览量写放大收口（v3.1.3 M8）**：浏览量改为缓存累加 + 周期/阈值合并回库（合并失败增量放回不丢数），消除逐请求写事务并修复整页缓存命中时计数不增长。
- **首页 N+1 治理（v3.1.3 M9）**：首页区块 3 条 SQL 批量拉取、栏目树请求级缓存（内容 CRUD 后经 `clear_content_cache` 统一失效），降低高频页面的 DB 压力面。
- **用户名唯一性竞态兜底（v3.1.3 M10）**：并发重名提交捕获 `IntegrityError` 回滚为业务错误提示，不再泄漏 500 异常页。

### v3.1.8 安全加固专项（GitCode issue #12，SAST 深度审计 P0+P1）

- **主题模板 SSTI 修复（VULN-001）**：**全站模板环境统一沙箱化**（`_SandboxedFlaskEnvironment`，前台 render_template 链与构建器直渲链同源），沙箱阻断 `__class__`/`__mro__`/`__subclasses__`/`__globals__` 等属性内省及 `|attr` 过滤器拼接绕过；模板 globals 与渲染上下文不暴露 `config` 对象，`request` 以只读白名单代理注入（阻断 `request.application.config` 逃逸链）；主题包上传模板静态审计（`app/utils/template_safety.py`）在表达式维度拦截 `|attr`、`config` 引用、`request` 白名单外属性/下标、`cycler`/`joiner`/`namespace`/`lipsum` 等。官方 8 套主题全量扫描零命中。
- **插件包上传 RCE 修复（VULN-002/009）**：插件包直传开关 `plugin_upload_enabled` **默认关闭**（插件管理页可显式开启）；上传包经 **AST 语法树源码审计**（`app/utils/plugin_safety.py`）：禁止导入 `subprocess`/`importlib`/`sys`/`builtins`/`operator` 等高危模块，禁止 `from os import system` 具名导入、`os.system` 限定名调用、`eval`/`exec`/`__import__`/`compile` 裸调用、危险 dunder 属性访问与动态属性名 `getattr`，杜绝字符串黑名单的拼接/变体绕过。官方插件为预装不经审计。
- **敏感凭证加密入库（VULN-003）**：`oss_*_secret`、`*_password`、`api_token`、`jwt_secret_key`、`search_meili_key` 等敏感配置改为 Fernet（`cryptography`）加密入库，密文 `gAAAAA` 前缀可识别；历史明文首次读取时自动加密回写（惰性迁移，无需 Alembic 脚本）。加密密钥与 SECRET_KEY 独立：环境变量 `ZHYCMS_ENC_KEY` > `instance/enc_key` 持久化文件（0600）> 首次启动自动生成。密钥不可用时优雅降级并告警。
- **SSRF 防护统一（VULN-004/005）**：公共工具 `app/utils/url_safety.py::assert_safe_external_url`（协议白名单 + hostname 精确白名单 + 内网/回环/链路本地/保留/多播/未指定 IP 拒绝），并覆盖非常规 IPv4 字面量（十进制 `2130706433`、十六进制 `0x7f000001`、八进制 `0177.0.0.1`、短格式 `127.1`，经 `socket.inet_aton` 归一化）、IPv4-mapped IPv6 递归判定与 `0.0.0.0/8`；非白名单域名经 `getaddrinfo` 解析后逐条记录判定（防 DNS 重绑定，解析失败 fail closed），白名单精确命中的可信域名跳过解析。企业微信 Webhook 强制 HTTPS + 域名精确等于 `qyapi.weixin.qq.com`（修复子串匹配绕过）；会员插件短信 Webhook 在保存时与发送前（占位符替换后的最终 URL）各校验一次。
- **JWT 密钥隔离（VULN-006，v3.2.6 站点级）**：`jwt_secret_key` 为空时启动自动生成随机密钥并加密持久化，**不回落 SECRET_KEY**；v3.2.6 起该键按站点生效，各站点可配置独立密钥。v3.2.8 起非默认站点未单独配置密钥时，不再共用默认站点密钥，而是以应用级密钥 + 站点 id 派生独立密钥；默认站点沿用原密钥以兼容存量 token。JWT 按当前站点密钥签发与校验，A 站点的 token 在 B 站点校验失败；更换某站点密钥后该站已签发 token 立即失效。v3.1.9 的 Redis `jti` 吊销机制保留。
- **CSP 第三方资源白名单（F-001）**：CSP 构建抽为 `_build_csp()`，基础策略与 v3.1.7 逐字节一致；后台「系统设置 → 后台安全」可为 `script-src`/`style-src`/`img-src`/`font-src`/`connect-src`/`media-src`/`frame-src` 配置换行分隔的来源白名单（`https://host[:port]` 精确源或 `*.example.com` 子域通配），保存时逐行校验（拒绝裸 `*`、非 http/https、userinfo、query/fragment、空格引号）。`frame-ancestors` 防点击劫持基线与 SVG 沙箱 CSP 永不读取白名单。

### v3.1.9 可被利用缺陷修复（GitCode issue #14 + SAST 续项）

- **插件 AST 间接引用绕过（VULN-022）**：插件源码审计升级为**两遍 AST 分析**——先收集 import 别名（`import os as x`、`from os import system as s`）与赋值传播（`x = os.system`、`y = x`），再按还原后的限定名做调用判定；`getattr(os, "system")` 类危险属性获取直接拒传。Issue #14 实测 Payload 全部拦截，合法 `os.path` 别名不误伤。
- **JWT 服务端吊销（VULN-007）**：配置 `REDIS_URL` 时，登出把 `jti` 写入 `zhycms:jwt:blacklist:<jti>`（TTL 为剩余有效期），`token_in_blocklist_loader` 使已登出 token 立即 401；Redis 运行期故障降级放行并告警，不返回 500。未配置 Redis 时维持“客户端删除 + access token 自然过期（默认 15 分钟）”语义。
- **会话固定防护（VULN-008）**：后台登录与会员登录（密码/短信/OAuth/注册自动登录）在建立登录态前 `session.clear()`，攻击者预置的 Session 键不会带入登录后会话。
- **SQL LIKE 通配符注入（VULN-010）**：`app/utils/db_utils.py::escape_like` 统一转义 `%`/`_`/`\`，5 处后台/API/搜索 LIKE 查询显式传入 `escape`，搜索 `%` 不再放大结果集（v3.1.10 补齐审计日志列表/导出、招聘与产品插件的后台列表/API/SQL 回退搜索共 6 文件遗漏，全库 `.like()` 已零遗漏）。
- **Meilisearch 地址校验（VULN-011）**：`assert_http_url()` 限定 http/https、要求 hostname 非空、拒绝 userinfo；**默认允许内网地址**（内网 Meilisearch 属常见合法部署），保存与使用前各校验一次，非法地址回退默认并告警。
- **生产 DEBUG 阻断（VULN-012）**：`ZHYCMS_ENV=production` 且 `DEBUG=True` 时启动直接失败，杜绝 Werkzeug 调试器暴露（可 RCE）；本地 `default` 配置仅告警。
- **错误信息脱敏（VULN-013）**：初始化向导数据库连接失败不再回显 `e.orig`（主机/端口/驱动/栈），对外固定文案，详情仅写日志。
- **验证码随机源（VULN-020）**：验证码文本改用 `secrets.choice`（密码学安全随机源）。
- **碎片操作审计（VULN-021）**：碎片删除/启停写入审计日志（`OP_DELETE` / `OP_UPDATE`）。

### v3.1.10 纵深防御与合规加固（GitCode issue #14 残留 Low/Info + SAST P3）

- **模板审计下标拼接检测（VULN-023）**：主题模板静态审计新增"下标内字符串拼接"规则（如 `{{ ''['_'+'_class'+'__'] }}`、`{{ x['__gl'~'obals__'] }}`），上传期即拒传；运行期 Jinja 沙箱本已拦截，此为审计层冗余防线。
- **加密 fail-open 高可见度告警（VULN-025）**：`ZHYCMS_ENC_KEY` 与 `instance/enc_key` 均不可用时，记 error 日志（每进程一次，不刷屏），后台所有页面顶部渲染红色常驻横幅，「系统设置 → 后台安全」页显示「敏感配置加密：未启用」状态行；不拒绝启动、不改变加解密读写语义。
- **CORS 通配符收紧（VULN-014）**：新保存的 `api_cors_origins` 拒绝 `*`、`null` 与非 http(s) 格式（逐项校验 `http(s)://host[:port]`）；存量已配 `*` 不清空、运行时行为不变，API 设置页显示红色告警建议整改。
- **后台管理员密码策略（VULN-015，v3.2.4 可配置）**：后台所有设置新密码入口（初始化向导、个人改密、用户管理新建/编辑/重置）统一要求 ≥12 位且同时包含大写字母、小写字母、数字、特殊字符（`app/utils/password_policy.py`）；v3.2.4 起可在「全局设置 → 后台安全」（仅超管可见）调整最低位数与四类字符要求，默认保持 12 位严格策略，最低位数低于 8 位时需二次确认；**存量密码哈希不受影响，会员端维持 6 位策略不变**。
- **依赖治理（VULN-016）**：评估 puremagic 替换 python-magic——实测 12 类文件样本 7 类 MIME 识别不一致（exe/elf/php/纯文本识别失败或误报），**不满足上传恶意文件拦截需求，保留 python-magic**；Flask-Session 0.8.0 已为最新版无需变更；新增 `.github/dependabot.yml`（pip + github-actions 周更）。
- **CI Actions pin SHA（VULN-017）**：CI 工作流 10 处 `actions/checkout`、`actions/setup-python` 浮动标签替换为完整 commit SHA（保留版本注释），配合 dependabot 自动提升级 PR。
- **TestingConfig 密钥防护（VULN-018）**：非 testing 配置下使用 TestingConfig 固定 SECRET_KEY 时启动直接 `SystemExit`，杜绝测试密钥误带生产。
- **LIKE 通配符转义补齐（VULN-010 续项）**：补齐 v3.1.9 遗漏的 6 文件——审计日志列表与导出（keyword/username）、招聘插件岗位后台列表与 SQL 回退搜索（含翻译表）、产品插件后台列表/API 列表与 SQL 回退搜索（含翻译表），全部统一 `escape_like` + 显式 `escape`，全库扫描零遗漏。
- **SSRF DNS TOCTOU 与 Markdown 内联 HTML（VULN-024/019，文档）**：维持既有披露与防护建议（见下方基线第 11/12 条），应用层不新增代码。

### v3.2.x 站群权限与配置隔离

- **站点维度 RBAC（v3.2.3）**：角色绑定支持 `site_id`，`has_permission()` 按站点求值，站点管理员仅能在授权站点内管理账号与内容；审核员/编辑/只读查看员不再持有全局 `site:manage`，越站访问由后台站点归属守卫直接拒绝。
- **日志可见性（v3.2.6）**：审计/登录日志仅超级管理员与站点管理员可见；站点管理员仅能查看自己被授予 `site_admin` 角色的站点，后端列表、筛选、导出、过期清理与仪表盘查询均按同一范围过滤，前端菜单同步隐藏；内容审核员、只读查看员预设角色移除 `system:audit_log`。
- **站点级内容 API（v3.2.6）**：`api_enable` / `api_auth_mode` / `api_token` / `jwt_secret_key` / 缓存 TTL / CORS / 速率限制改为站点级配置；JWT 按当前站点密钥签发与校验，跨站 token 不通用，站点密钥更换后该站旧 token 立即失效；`api_token`、`jwt_secret_key` 仍以实例级加密密钥入库（国际算法 Fernet / 国密 SM4，VULN-003）。
- **站点级通知与编辑器（v3.2.6）**：表单通知收件人/SMTP/企业微信 Webhook 与默认编辑器按站点存储，前台表单通知只读取所属站点配置，避免跨站通知泄漏到其他站点的收件人。
- **Redis 状态页仅超管（v3.2.6）**：`/admin/settings/redis` 对非超级管理员直接 403，侧边栏菜单项仅超管可见；Redis 连接串与运行状态不再暴露给站点管理员。
- **后台菜单按作用域拆分（v3.2.5）**：侧边栏区分「站点设置（当前站点）」与「全局设置（全站共用）」，站点管理员不可访问的平台级入口（站点管理、插件管理、Redis 等）按权限与超管身份隐藏，减少越权尝试面。
- **密码复杂度可配置（v3.2.4）**：仅超级管理员可在「全局设置 → 后台安全」调整后台密码策略；默认仍为 12 位加强制四类字符，最低位数低于 8 位时需二次确认，防止误配弱策略。
- **站点备份导入（v3.2.8）**：ZIP 导入前校验 manifest 与格式标识，拒绝路径穿越、符号链接、异常压缩比与超出解压上限的包；导入需 `site:manage` 权限并写审计日志。备份下载使用 30 分钟有效的签名 URL，上传的备份文件存放于非 Web 可访问目录。
- **站点权限 fail-closed（v3.2.8）**：站点权限查询异常、无任何角色或站点绑定时一律拒绝访问，不再回退为全站可见；站点删除与批量操作仍排除默认站点。
- **API 与会员内容边界（v3.2.9）**：API 登录接入失败计数与临时锁定，令牌使用时复核账号删除、禁用和锁定状态；内容 API 不输出会员专属栏目及文章。
- **短信与上传防护（v3.2.9）**：短信验证码使用服务端密钥 HMAC，连续失败自动作废并对相关接口限流；SVG 上传经白名单净化，后台退出登录仅接受带 CSRF 的 POST。
- **多进程部署一致性（v3.2.10）**：多 worker / 多实例必须配置 `REDIS_URL`，限流、缓存、会话与调度器领导者锁共享后端，避免防爆破计数与定时任务在进程间失效或重复执行；未配置 Redis 时记录 ERROR 并在后台显示告警，可设置 `ZHYCMS_REQUIRE_REDIS=1` 拒绝降级启动。`ZHYCMS_SCHEDULER_ENABLED` 可关闭内置调度，交由受控的外部 cron。
- **API 写端点默认关闭且仅接受 JWT（v3.2.11）**：`api_write_enable` 默认 `off`，写接口对外表现为 404；开启后静态 `X-API-Token` 不能调用写接口，必须是有效 Bearer JWT，并按账号 + IP 限流。写入复用后台服务层，按 RBAC 权限与栏目授权校验，发布操作额外校验栏目发布标志，全部写操作写审计日志。OpenAPI 契约与 `openapi.json` 仅暴露公开 API，不包含后台管理路由。
- **Webhook 外送防护（v3.2.12）**：订阅仅限 `site:manage` 管理且按站点隔离；接收地址在保存与每次发送前都做 SSRF 校验，默认仅 HTTPS 公网（`webhook_allow_http` / `webhook_allow_private` 默认 `off`），投递不跟随重定向。签名密钥 Fernet 加密入库、仅创建/轮换时完整显示一次，列表只显示掩码；事件载荷不含密码、密钥、完整手机号/邮箱与表单提交值。每订阅每秒 5 次限速，失败重试 2 次后终态并写审计，错误响应体仅保留前 2KB；消费方应校验 `X-ZhyCMS-Signature` 并按 `X-ZhyCMS-Delivery` 幂等（见 `docs/WEBHOOK.md`）。
- **openGauss 驱动来源与校验（v3.3.0）**：应用只从 openGauss 官方发布地址下载驱动（`opengauss.obs.cn-south-1.myhuaweicloud.com`，7.0.0 / openEuler22.03 / x86_64），构建 `:opengauss` 镜像时可覆盖 `OPENGAUSS_PY_URL`；生产环境建议固定 URL 并自行校验下载包的 sha256 后再构建。驱动包内的 `libssl.so.3` / `libcrypto.so.3` 会覆盖系统 OpenSSL 并导致 Python `_ssl` 失效，镜像构建与文档均要求删除该两个库，仅保留 `libpq` 等依赖。项目不捆绑该驱动，默认镜像不安装。
- **openAMDC 镜像构建来源（v3.3.0）**：`pollybird/openamdc` 由仓库 `docker/openamdc/Dockerfile` 从 AtomGit 官方仓库构建，`OPENAMDC_REF` 固定 commit `6758505d722a7efa0fd64dec5164e19885942f87`；镜像以非 root（uid 999）运行、关闭持久化、默认 `protected-mode no`，仅应在内网或受控容器网络中使用，不应直接暴露到公网；许可证（Mulan PSL v2）随镜像位于 `/usr/share/licenses/openamdc/LICENSE`。
- **加密体系可插拔（v3.3.5）**：敏感配置、密码哈希、JWT / Webhook / 会话签名统一走 `CryptoProvider`；全新安装可选国际算法或国密（SM4 / SM3 / HMAC-SM3 / PBKDF2-SM3）。`instance/crypto_profile.json`（权限 600）与 `instance/enc_key` 共同决定国密数据解密能力，**备份必须包含 `instance/`**；存量安装不写 profile 文件，行为与 v3.3.4 一致。国密安装产生的 `gm1:` 密文旧版本无法解密，不支持直接降级。

## 安全配置基线（部署方自查）

1. **会话密钥**：生产环境显式设置 `ZHYCMS_SECRET_KEY` 为随机长字符串（`python -c "import secrets; print(secrets.token_hex(32))"`）；未设置时首次启动会自动生成并写入 `instance/secret_key`（权限 600），需妥善备份该文件（丢失会导致所有会话失效）。
2. **运行模式**：以 `ZHYCMS_ENV=production` 或 gunicorn（`wsgi:app`）运行，确保 `DEBUG=False`（v3.1.9 起 production 下开启 DEBUG 会直接拒绝启动）。
3. **HTTPS**：前置 Nginx 反代并启用 HTTPS，会话 Cookie `Secure` 属性才能生效；反向代理负责剥离 `Server` 响应头。
4. **文件权限**：数据库账号遵循最小权限原则；`instance/` 整目录权限收敛为 600/700（含 `secret_key`、`db_config.json`、`backups/`）。
5. **备份**：定期在后台「备份运维」导出备份，验证 `instance/backups/` 的磁盘余量；恢复上传的备份文件不会残留 Web 目录。
6. **密钥轮换**：升级 v2.4.1 后若此前使用过默认硬编码密钥，请立即轮换 `ZHYCMS_SECRET_KEY`（或删除 `instance/secret_key` 让系统重新生成），旧会话会失效需重新登录。
7. **反向代理 / CSRF 同源校验（v2.4.2）**：CSRF 防护基于 `Origin/Referer` 与请求 `Host` 头比对，Nginx 反代需确保 `proxy_set_header Host $host;`（标准配置即满足）；若站点同时绑定多个域名访问，跨域名提交表单会被 403 拦截，属预期行为（同一域名访问正常）。REST API 调用（X-API-Token 鉴权）不受影响。
8. **Redis / openAMDC 安全（v2.5.0 / v3.3.0）**：启用缓存后端后，建议配置密码（Redis `requirepass` 或 ACL；openAMDC 镜像默认未设密码），仅监听内网地址，生产环境通过防火墙限制 6379 端口访问；openAMDC 镜像默认 `protected-mode no`，不得直接暴露公网。`REDIS_URL` 中的密码与数据库 URI 中的密码一样属于敏感信息，不应入版本库（`.env` 已在 `.gitignore` 中）。
9. **加密密钥（v3.1.8）**：敏感配置加密密钥优先取环境变量 `ZHYCMS_ENC_KEY`（可用 `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 生成）；未设置时首次启动自动生成并写入 `instance/enc_key`（权限 600），**务必随 `instance/` 目录一并备份**（丢失后已加密的敏感配置无法解密，需在后台重新录入）。多实例/容器部署必须各实例配置相同的 `ZHYCMS_ENC_KEY`；轮换密钥前请先在后台记录并重新保存各敏感配置。
10. **插件包直传（v3.1.8）**：`plugin_upload_enabled` 默认关闭，仅在确需后台上传第三方插件 zip 时临时开启，用完建议关闭；上传包需通过静态源码审计，请仍只安装来源可信的插件。
11. **SSRF 与 DNS 重绑定残余风险（v3.1.8）**：`url_safety.py` 已在校验时对外部域名做 DNS 解析并逐条记录判定（解析失败 fail closed），可拦截绝大多数重绑定攻击。但 DNS 校验与实际 HTTP 请求之间存在 TOCTOU 时间窗——攻击者理论上可在校验通过后翻转 DNS 记录指向内网（典型 TTL=0 双重应答）。**彻底防御需在网络层兜底**：生产环境应配置出口防火墙（egress firewall）或出口代理，禁止应用服务器主动访问内网网段（`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`、`169.254.0.0/16`、`127.0.0.0/8`、云元数据地址 `169.254.169.254` 等），仅放行确需访问的外部服务端口。iptables 示例：`iptables -A OUTPUT -d 169.254.169.254 -j DROP`。使用云主机时建议同时开启云厂商的元数据服务加固（如 IMDSv2 强制 token 模式）。
12. **Markdown 内联 HTML（v3.1.10）**：后台 Markdown 渲染（`app/utils/markdown_render.py`）允许内联 HTML（标准 Markdown 语义），当前**仅后台管理员可编辑内容**，风险可控。若未来开放前台投稿/评论等不可信来源的 Markdown 渲染，**必须先接入 `bleach` 白名单过滤后再渲染**，否则存在存储型 XSS 风险。
13. **站群多站点配置（v3.2.6）**：多站点部署时，为每个站点分别配置内容 API 开关、鉴权方式、`api_token` 与 `jwt_secret_key`，不要跨站共用密钥；站点管理员只授予其实际负责站点的 `site_admin` 角色（审计/登录日志可见范围即以此为准）；Redis 缓存状态仅超级管理员可见，站点管理员无权限查看。升级到 v3.2.6 需执行迁移 `0016`（`login_logs.site_id`），迁移前登录日志仅超管可见。

## 合规状态声明

本项目在系统架构、访问控制、日志审计、数据保护等设计环节，参照了 GB/T 22239-2019《信息安全技术 网络安全等级保护基本要求》中第二级安全要求的相关条款，以提升项目的基线安全水平。

但须明确：

1. **未开展等级测评。** 本项目未委托符合规定条件的测评机构，依据《信息系统安全等级保护测评要求》开展等级测评，未形成具有法律效力的测评报告。
2. **未取得备案证明。** 本项目未在公安机关完成等级保护备案，不具备《信息系统安全等级保护备案证明》。
3. **“参照设计”不等于“通过测评”。** 等级保护制度采用备案与测评机制，而非认证机制；不存在“等保认证证书”或“合格证书”。设计层面的参照，仅表明项目在构建时参考了相关技术标准，不构成对项目安全状况已达到等保二级要求的确认，亦不产生任何合规证明效力。
4. **部署方责任自负。** 开源代码提供的是基础安全能力。任何将本项目部署于实际业务环境的运营者，应当依法自行判定是否属于等级保护对象及其级别，并独立完成定级备案、建设整改、等级测评及持续监督等全部合规义务。项目作者与贡献者不对部署方未履行前述义务所产生的后果承担责任。
