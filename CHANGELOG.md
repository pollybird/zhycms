# 更新日志（Changelog）

本文件记录最近的显著变更；更早版本按大版本归档（见文末「历史版本（归档）」）。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本 2.0.0](https://semver.org/lang/zh-CN/)。

> **许可证说明**：自 v3.2.7 起，本项目许可证由 Apache License 2.0 变更为木兰宽松许可证第2版（Mulan PSL v2），全文见 [LICENSE](./LICENSE)；v3.2.6 及之前版本仍按 Apache License 2.0 提供，全文见 [licenses/LICENSE-APACHE-2.0](./licenses/LICENSE-APACHE-2.0)。

## [3.4.1] - 2026-12-27

**部署安全与测试稳定性修复**：新增可选的反向代理头解析（真实 IP / HTTPS 协议识别）、消除多 worker 无 Redis 时定时任务重复执行、修复默认安装与 compose 的弱口令、补列表查询复合索引，并把依赖安装改为带哈希的锁文件。**有数据库迁移 `0022`（新增复合索引）与 `0023`（修正 sitemap 文章优先级错误默认值），均自动执行、幂等可重放**，无新增运行依赖。

### Added

- **反向代理头解析（可选）**：新增 `app/core/proxy.py`、环境变量 `ZHYCMS_TRUSTED_PROXY_COUNT`（默认 `0` 不信任任何 `X-Forwarded-*` 头）以及**后台「安全设置 → 访问来源识别（反向代理）」配置项**（`trusted_proxy_count`，全局键；后台设置优先、环境变量仅作回退，保存即时生效，页面自带「当前请求检测」帮助非技术管理员判断该填几层）。设为代理层数（nginx 单层转发为 `1`）后按请求动态接入 Werkzeug `ProxyFix`，`remote_addr`、`url_scheme`、`Host` 取自转发头：限流键恢复为真实访客 IP、审计与登录日志不再记录代理地址、异地登录判断生效、`sitemap.xml`/`robots.txt` 与接口返回的绝对 URL 变为 `https://`。
- **依赖锁文件**：新增 `requirements.lock`（运行 + 开发依赖）、`requirements-prod.lock`（运行 + gunicorn/gevent）、`requirements-dm.lock` 与 `requirements-opengauss.lock`（信创可选依赖），均由 `uv pip compile --universal --python-version 3.10 --generate-hashes` 生成，覆盖 Python 3.10–3.14 的 markers；CI 与 Dockerfile 改为 `pip install --require-hashes` 安装。达梦锁额外约束 `SQLAlchemy<2.1`（`dmSQLAlchemy 2.0.17` 依赖 SQLAlchemy 2.0 的 `await_fallback`，2.1 起已移除）。
- **迁移 `0023`（v3.4.1）**：把历史写入的非法 sitemap 文章优先级 `6.0` 就地修正为 `0.6`（`<priority>` 协议取值 0.0–1.0；管理员手工设过的其他合法值不动）。
- **迁移 `0022`（v3.4.1）**：新增复合索引 `ix_articles_list_query (site_id, column_id, status, is_deleted, sort_order, published_at)`，覆盖前台列表分页的过滤 + 排序组合，避免大表分页退化为 filesort + 回表。
- **压测工具入库**：新增 `scripts/bench_seed.py`（幂等造数，支持 `--articles/--slug/--clean/--db-uri`）、`scripts/bench_loadgen.py`（标准库 `http.client` + 线程池 keep-alive，多 URL 轮询，输出 QPS/p50/p95/p99）、`scripts/bench_suite.py`（A–F 场景 × 并发矩阵编排，Markdown + JSON 报告，`--no-page-cache` 复现缓存关闭口径）；均无需新增依赖，配套 `tests/test_bench_scripts.py` 与 [压测报告](docs/STRESS_TEST_REPORT.md)。
- **测试**：新增 `tests/test_proxy_fix_v341.py`（默认不信任 / 单层代理 / 多层代理 / 非法配置回退）；`tests/conftest.py` 提供 `make_png_1x1()` 与 `png_1x1` fixture；开发依赖新增 `pytest-randomly`，CI 新增 `random-order` job（3 个种子）。

### Changed

- **Docker / 安装向导（重要）**：`GUNICORN_WORKERS` 默认值由 `4` 改为 `1`（`docker-compose*.yml`、`Dockerfile`、`docker/.env.example`）。未配置 `REDIS_URL` 时多 worker 会让定时任务重复执行、限流/缓存各自为政；`docker/install.sh` 把「不启用 Redis/openAMDC」与「worker>1」做成互斥选项（自动启用 Redis 或回退单 worker）。
- **模型关系**：`Article.field_values` 由 `lazy='joined'` 改为 `lazy='select'`，列表分页不再 LEFT JOIN 字段值表（消除行数放大与大文本回表）；前台详情、后台编辑与内容 API 详情改为显式 `selectinload` 批量取回。
- **运行形态告警**：`runtime_guard` 的多 worker 无 Redis 提示补充整改动作（改单 worker 或用 `docker/install.sh` 启用 Redis）。
- **覆盖率门禁 50% → 60%**：CI `coverage` 任务 `--cov-fail-under` 提升到 `60`（当前实测 64.3%，留约 4 个百分点余量），仅影响 CI 门禁，不影响本地运行。
- **CI**：`test`/`typing`/`coverage` job 改用 `requirements.lock` 哈希安装，`test` 与 `random-order` job 安装系统依赖 `libmagic1`，使上传校验走与生产一致的 python-magic 分支。

### Security

- **compose 数据库口令强制校验**：`MYSQL_PASSWORD`/`MYSQL_ROOT_PASSWORD`/`MARIADB_*`/`POSTGRES_PASSWORD`/`OPENGAUSS_PASSWORD`/`KINGBASE_PASSWORD`/`POLARDB_PASSWORD` 全部由 `${VAR:-弱默认值}` 改为 `${VAR:?错误提示}`，不再回退 `root`/`zhycms`/`Kingbase123` 等公开弱口令；`docker/.env.example` 对应项置空并注明生成方式，`docker/install.sh` 在 SQLite 场景也会生成占位口令以保证 compose 插值通过。
- **修复代理后限流失效与审计失真**：此前 nginx 部署下所有访客共享 `127.0.0.1` 一个限流桶、日志记录代理 IP、sitemap 生成 `http://`（详见 `ZHYCMS_TRUSTED_PROXY_COUNT`）。

### Fixed

- **测试环境依赖系统 libmagic**：两个上传用例手写的 PNG 常量 IDAT CRC 错误，未安装 libmagic 时回退内置嗅探会返回 400；改为 Pillow 现场编码合法 PNG，有/无 libmagic 均可通过。
- **测试顺序依赖**：测试会话此前会真正启动内置 APScheduler（`TESTING` 配置并不阻止），每 10 秒的 Webhook 投递线程会与用例抢同一批事件行并把状态置为 `delivering`，导致 `test_deliver_rejects_private_url` 仅在长时间/全量顺序运行时失败；`tests/conftest.py` 现在显式设置 `ZHYCMS_SCHEDULER_ENABLED=0`。另有 3 个既有顺序依赖（栏目列表断言、SVG 上传用例受前序用例改写的 `admin_prefix` 影响）一并修复，随机顺序跑（`pytest-randomly` 多种子）全绿。
- **Webhook 投递卡死**：worker 在投递中途崩溃时事件会永久停留在 `delivering`（只有 pending 能被领取），只能手工重试；现在领取时写入 300s 租约（复用 `next_retry_at`），每轮投递入口先把租约过期的事件回收为 `pending` 再投递，保持 at-least-once 语义（消费方按 `X-ZhyCMS-Delivery` 幂等）。
- **sitemap 文章页优先级错误**：`Setting.DEFAULTS['seo_sitemap_priority_article']` 误写为 `6.0`（sitemap 协议 `<priority>` 合法范围 0.0–1.0），导致 `sitemap.xml` 与产品/招聘插件 sitemap 输出非法优先级；默认值改为 `0.6`，迁移 `0023` 修正已入库的 `6.0`，后台「SEO 高级」新增服务端范围校验防止再次写入，并新增 `tests/test_sitemap_priority_v341.py` 守住默认值与实际输出。

### Notes

- 升级后行为变化：Docker 部署的 worker 默认值变为 1（需要并发请同时启用 Redis 并显式调大）；直接使用 `docker compose` 而未提供数据库口令会**启动时报错**（提示缺失变量名），请运行 `docker/install.sh` 或手工填写 `.env`。
- 反向代理识别为**显式开启**：未设置 `ZHYCMS_TRUSTED_PROXY_COUNT` 时行为与 3.4.0 完全一致。
- 新增 [docs/STRESS_TEST_REPORT.md](docs/STRESS_TEST_REPORT.md)：v3.4.1 单机 HTTP 压测报告（2 万篇文章、6 个场景 × 2 种部署形态 × 2 档并发），含复合索引收益量化（列表分页 QPS 约 5.8 倍）与瓶颈/优化建议。

## [3.4.0] - 2026-12-26

**前端技术栈升级（双栈并存）**：后台与 8 套官方主题迁移到 Bootstrap **5.3.9** + jQuery **4.1.0**（后台另用 AdminLTE **4.10.5**）；用户自制主题默认继续运行 Bootstrap 4.6.2 + jQuery 3.6.4，旧版资产保留在仓库，升级当天不会白屏。**无数据库迁移（仍为 `0021`），无新增 Python 依赖**（新增资产均为静态文件，随包分发）。

### Added

- **前端双栈基础设施**：新增 `ui_assets('frontend'/'admin')` 与 `asset_url()` 全局函数，按 `current_ui_stack` 输出对应 `<link>`/`<script>` 并附带 `?v={{ CMS_VERSION }}` 缓存破坏参数；栈判定顺序为「站点设置 `frontend_ui_stack` → 主题 `manifest.assets.ui` → 默认 legacy」。
- **兼容层**：`app/static/vendor/compat/bs4-bridge.css/js`——旧类名（`.form-group`、`.jumbotron`、`.card-deck`、`.ml-*` 等）仅在 `body.zhycms-modern` 与 `.zhycms-user-content` 作用域内降级；`data-toggle/data-target/data-dismiss` 等属性自动改写；为 `$.fn` 补齐 modal/tooltip/dropdown 等插件桥。新增 `jquery-migrate 4.0.2` 与 `compat/jquery-legacy.js` 补丁。
- **站点设置**：新增「前台前端栈」选项（`auto` / `legacy` / `modern`），按站点保存，可作为主题升级灰度与故障回退开关；页面缓存键纳入栈标识，切换即时生效。
- **插件前台双栈宏**：新增 `app/frontend/templates/_ui/stack.html`，按栈输出 `form-group↔mb-3`、`btn-block↔w-100`、`badge-*↔text-bg-*`、`data-toggle↔data-bs-toggle` 等标记，供插件前台模板与构建器组件共用。
- **兼容工具与门禁**：新增 `scripts/check_theme_compat.py`（主题栈报告，支持 `--theme` / `--path` / `--json`）与 `scripts/check_frontend_legacy.py`（CI 门禁：官方模板无 BS4 残留 + `ui_assets` 引用的 vendor 文件齐全）；CI 新增 `frontend-gate` job。
- **后台短信验证插件（`admin_sms_2fa`）**：新增官方内置插件（默认不启用）。启用并在「后台短信验证」页绑定管理员手机号后，后台登录在密码校验通过后还需输入短信验证码；支持日志 / 阿里云短信 / 通用 HTTP 三种通道，可配置验证码有效期、发送间隔、每日上限、单码失败上限，以及未绑定手机号账号「跳过验证 / 禁止登录」策略；启用时自动创建 `admin_sms_2fa_bindings` / `admin_sms_2fa_codes` 两张表，核心无迁移。
- **登录二次验证扩展点**：核心新增 `PluginBase.admin_login_challenge()` 与 `plugin_system.admin_login_challenge()`，并把登录收尾逻辑抽为 `finish_admin_login()`，插件验证通过后复用同一套会话、登录日志与审计写入。
- **测试**：新增 `tests/test_frontend_ui_stack.py`、`test_frontend_legacy_render.py`、`test_admin_ui.py`、`test_plugin_templates_bs5.py`、`test_frontend_tools.py` 等，覆盖栈判定、双栈渲染、模板扫描与工具 CLI；新增 `tests/test_admin_sms_2fa.py` 覆盖登录拦截、验证码校验、失败上限、重发频控与绑定管理。

### Changed

- **后台（58 个模板）**：`admin/base.html` 重写为 AdminLTE 4 结构（`app-wrapper` / `app-header` / `app-sidebar` / `app-main`），新增 `admin/_ui/` 卡片、分页、消息闪现、布局宏；模板统一改 `data-bs-*`、BS5 表单结构、`text-bg-*`、`ms/me-*`、`text-end/start` 等；`login.html` 不再依赖 jQuery；`editor.js` 的 7 处 `$().modal(...)` 改为 `bootstrap.Modal` 原生 API。
- **官方主题（8 套 / 147 个模板）**：全部迁移到 Bootstrap 5 标记与 `ui_assets('frontend')`，manifest 版本升 **3.0.0** 并声明 `"assets": {"ui": "bs5"}`；主题 CSS 去掉对 BS4 专属类名的依赖；`education`/`catering` 首页友情链接位置修正到 footer 上方。
- **插件（43 个模板 / 11 个插件）**：后台插件模板改 BS5 原生标记；前台插件模板（会员、产品、招聘、教程、构建器组件）通过 `_ui/stack.html` 按栈输出；11 个插件版本升 **2.0.0**（`__init__.py` 与 `manifest.json` 同步）。
- **页面构建器**：核心组件模板（carousel / alert / grid-row / video-embed / text / image / icon-box / article-* 等）改为双栈输出；轮播改 BS5 原生属性与结构；构建输出外层包裹 `.zhycms-user-content`，`.zbw-page-root` 契约不变。
- **文档**：`THEME_TEMPLATE_API.md` 新增双栈契约与 manifest `assets` 字段；`PLUGIN_DEV.md`、`PAGE_BUILDER.md`、`CONTRIBUTING.md` 同步前端规范与门禁命令。

### Security

- 全部前端资产本地化，不引入 CDN；`ui_assets()` 输出路径经服务端固定白名单拼接，模板不再硬编码 vendor 版本路径。
- CSP 策略保持不变（`script-src 'self' 'unsafe-inline'`）；兼容层脚本仅在本站点自有静态目录下加载。

### Notes

- **Bootstrap 4.6.2、jQuery 3.6.4、AdminLTE 3.2.0 文件全部保留**：legacy 前台主题与历史页面继续使用；AdminLTE 3 仅归档不再被引用。
- 自制主题无需任何改动即可继续运行；如需升级到 BS5，按 [主题模板开发 API](docs/THEME_TEMPLATE_API.md) §2.1 迁移并用 `scripts/check_theme_compat.py` 验证。

## 历史版本（归档）

主文件仅保留最近两个版本（3.4.1、3.4.0）；更早条目已按大版本归档，归档内容与原 CHANGELOG 逐字一致，仅相对链接路径上移至仓库根。

| 归档文件 | 版本范围 | 版本数 | 时间范围 |
| --- | --- | --- | --- |
| [docs/changelog/3.x.md](docs/changelog/3.x.md) | 3.3.7 – 3.0.0 | 33 | 2026-09-15 – 2026-12-19 |
| [docs/changelog/2.x.md](docs/changelog/2.x.md) | 2.6.4 – 2.0.0 | 16 | 2026-08-29 – 2026-09-12 |
| [docs/changelog/1.x.md](docs/changelog/1.x.md) | 1.1.0 – 1.0.0 | 2 | 2026-08-10 – 2026-08-17 |
