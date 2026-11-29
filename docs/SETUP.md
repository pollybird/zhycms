# 初始化向导（Setup Wizard）

v3.3.5 将单页初始化表单重构为 **4 步服务端向导**，新增加密算法选择、数据库连接测试与安装结果页。
代码入口：[app/admin/setup.py](../app/admin/setup.py)，模板目录 `app/admin/templates/admin/setup/`。

## 一、流程

```mermaid
flowchart LR
    S1[1. 环境检测] --> S2[2. 数据库与缓存]
    S2 --> S3[3. 安全与管理员]
    S3 --> S4[4. 演示数据确认]
    S4 --> I[执行安装]
    I -->|成功| D[结果页 /setup/done]
    I -->|失败| S4
```

| 步骤 | 内容 | 校验 |
| --- | --- | --- |
| 1 环境检测 | Python、依赖、`instance/` 写权限、已安装状态 | 版本过低/目录不可写会红色提示 |
| 2 数据库 | SQLite / MySQL / PostgreSQL / openGauss / KingbaseES / DM8 / PolarDB；缓存形态说明（按运行态识别显示 openAMDC / Redis） | 「测试连接」AJAX + 提交时服务端复核；设置 `ZHYCMS_DB_URI` 时显示「由部署环境统一配置」且不渲染连接输入框 |
| 3 安全与管理员 | 国际算法 / 国密算法；管理员账号、昵称、密码 | 国密依赖检测；密码策略与两次一致 |
| 4 演示数据 | 不生成 / 制造业 / 服务业 / 教育 / 餐饮 / 英文站；功能插件 | 展示数据库、算法、管理员、演示数据确认摘要 |

## 二、接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/setup` | 跳到当前允许的最高步骤（已安装则跳登录） |
| GET | `/setup/step/<1-4>` | 渲染步骤页（越级访问会被重定向） |
| POST | `/setup/step/<1-3>` | 保存并校验当前步，成功后进入下一步 |
| POST | `/setup/test-connection` | 数据库连接测试，返回 `{ok, message}`，**不落盘** |
| POST | `/setup/install` | 执行安装，成功跳 `/setup/done`，失败回显步骤与原因 |
| GET | `/setup/done` | 安装结果页（分阶段结果），随后清理向导状态 |
| GET | `/setup/status` | `{initialized,max_step,install_started,installed}` |
| GET | `/setup/progress` | `{status, phases}`（`idle/installing/done`） |

所有 POST 均受全局 CSRF 校验；`/setup/test-connection` 与 `/setup/install` 带限流
（20 次/分钟、10 次/分钟）。

## 三、状态与敏感信息

- 向导状态保存在 `instance/.setup_state.json`（权限 600），**不写入客户端 Session Cookie**；
- 其中包含数据库密码与管理员密码，安装成功后删除；失败时保留用于重试；
- 安装成功后写入 `instance/.installed` 标记；
- 未安装时访问任意业务页面会被重定向到 `/setup`。

## 四、安装阶段与幂等

`POST /setup/install` 依次执行：

1. **写入加密配置**：`instance/crypto_profile.json`（`intl` / `gm`）；
2. **构建数据库**：远端库写入 `instance/db_config.json` 并切换引擎、建表；SQLite 清理旧配置；
3. **初始化站点设置**：默认 `settings` + `settings.crypto_profile`；
4. **创建管理员**：首个管理员绑定超级管理员角色（已存在则跳过）；
5. **演示数据与插件**：按选择生成演示数据并启用插件。

- 重复提交安装：已存在 `.installed` 或已初始化时直接跳结果页，不会重复建管理员/演示数据；
- 某阶段失败：已成功阶段保留，重复点击「开始安装」会从失败阶段继续（管理员已存在会跳过）；
- 数据库切换失败会回退到原数据库并提示原因。

## 五、环境变量与自动化部署

| 变量 | 作用 |
| --- | --- |
| `ZHYCMS_ENV` | `production` / `development` / `testing` |
| `ZHYCMS_DB_URI` | 数据库 URI；设置后向导第 2 步显示「由部署环境托管」并跳过连接填写 |
| `ZHYCMS_CRYPTO_PROFILE` | `intl` / `gm`，覆盖 profile 文件；与向导选择需保持一致 |
| `ZHYCMS_CRYPTO_PROFILE_FILE` | 自定义 `crypto_profile.json` 路径（默认 `instance/`） |
| `ZHYCMS_ENC_KEY` | 主密钥（32 字节 URL-safe Base64） |

容器/编排环境推荐用 `ZHYCMS_DB_URI` 托管数据库，向导仅需完成安全与管理员、演示数据两步。

## 六、故障处理

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 第 2 步提示「请填写完整」 | 主机/库名/用户名缺失 | 补全后重试连接 |
| 第 2 步测试连接失败 | 网络、驱动缺失、账号权限 | 检查驱动（见第 1 步依赖列表）与数据库白名单 |
| 第 3 步国密选项置灰 | 缺少 `gmssl` 或 OpenSSL 无 SM3 | `pip install -r requirements.txt` 后刷新 |
| 安装失败停在某阶段 | 建库/写入权限/插件异常 | 按页面提示修复后再次点击「开始安装」 |
| 访问站点仍跳 `/setup` | 未写入 `.installed` 且无管理员 | 完成向导或检查 `instance/` 写权限 |

## 七、验证

```bash
pytest -q tests/test_setup_wizard.py
pytest -q tests/test_csrf.py
```

端到端亦可直接启动服务访问 `/setup`，完成后用向导创建的管理员登录后台。
