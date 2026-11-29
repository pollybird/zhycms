# 加密体系（国际算法 / 国密算法）

v3.3.5 起，敏感配置、密码哈希、Webhook 签名、JWT 与会话签名统一由 **CryptoProvider** 提供，
安装时在「国际算法 / 国密算法」二选一，**安装后不可更改**。

> 核心原则：**旧部署零改动**。未选择国密的存量安装，行为与密文格式与 v3.3.4 完全一致。

## 一、算法矩阵

| 能力 | 国际算法（默认） | 国密算法 |
| --- | --- | --- |
| 敏感配置对称加密 | Fernet：AES-128-CBC + HMAC-SHA256，`gAAAAA...` | SM4-CBC + HMAC-SM3，`gm1:` + URL-safe Base64(`iv[16]‖ciphertext‖mac[32]`) |
| 摘要 | SHA-256 | SM3 |
| HMAC | HMAC-SHA256 | HMAC-SM3 |
| 密码哈希 | werkzeug `scrypt`（原样保留，旧哈希可登录） | `pbkdf2_sm3$<iter>$<salt_b64>$<hash_b64>` |
| JWT | `HS256` | `HS-SM3`（服务端自签自验） |
| Webhook 签名 | `X-ZhyCMS-Signature: t=...,v1=<HMAC-SHA256 hex>` | 同头格式，`v1` 为 HMAC-SM3 hex |
| 会话/CSRF | Flask 默认 itsdangerous（SHA1） | itsdangerous + SM3 自定义摘要 |

以下**非安全用途保持 SHA-256**，避免缓存失效与外部契约破坏：前台/整页缓存键、上传去重
`content_hash`、ETag、OpenAPI 示例、日志追踪 ID。

## 二、密文识别与兼容读取

`decrypt_value()` 规则：

1. `gm1:` 前缀 → 用 SM4 解密；若当前 profile 非 `gm`，记录告警并拒绝静默降级；
2. `gAAAAA` 前缀 → 用 Fernet 解密（即使 profile=`gm` 也允许，保证升级/备份恢复可读旧数据）；
3. 其它 → 视为明文原样返回（保留历史「明文惰性加密」语义）。

```mermaid
flowchart TD
    A[读取配置值] --> B{前缀?}
    B -- gm1: --> C[SM4-CBC 解密]
    B -- gAAAAA --> D[Fernet 解密]
    B -- 其它 --> E[视为明文返回]
    C --> F{profile=gm?}
    F -- 否 --> G[告警：profile 与密文不匹配]
    F -- 是 --> H[返回明文]
    D --> H
    E --> H
```

## 三、密钥与 profile

- 主密钥沿用 `ZHYCMS_ENC_KEY` > `instance/enc_key` > 首次生成的 32 字节 URL-safe Base64，格式不变。
- 国密派生（`app/utils/crypto/keys.py`，SM3-KDF 计数器模式）：
  - `sm4_key = KDF(master, b'zhycms:gm:sm4:v1', 16)`
  - `mac_key = KDF(master, b'zhycms:gm:mac:v1', 32)`
  - 进程内缓存；主密钥变更自动失效。
- 权威 profile 文件：`instance/crypto_profile.json`
  ```json
  {"profile": "intl", "version": 1, "created_at": "2026-11-29T00:00:00"}
  ```
  权限 600；文件缺失视为 `intl`（存量安装无需任何迁移）。
- 环境变量 `ZHYCMS_CRYPTO_PROFILE=intl|gm` 可覆盖文件值（容器声明式配置），不一致时以环境变量为准并告警。
- `settings.crypto_profile` 仅用于后台展示与健康检查，不参与解密判断。

## 四、安装时选择

初始化向导第 3 步展示两个选项；点击「开始安装」时依次执行：写入 profile → 数据库 →
默认设置 → 管理员 → 演示数据/插件。国密依赖不可用时该选项禁用（见 [SETUP.md](SETUP.md)）。

- 国际算法：兼容既有生态，国际算法下的密文/签名与 v3.3.4 逐字节一致；
- 国密算法：SM4 + SM3 + HMAC-SM3，覆盖敏感配置、密码哈希、Webhook 与 JWT/会话签名。

## 五、依赖与部署

- `gmssl`（纯 Python）用于 SM4/SM3，已列入 `requirements.txt`（`gmssl==3.2.2`）；
  未安装时国际算法部署零额外开销，国密选项在安装向导中自动禁用。
  ```bash
  pip install -r requirements.txt
  ```
- 国密下即使缺少 `gmssl`，若运行环境 OpenSSL 支持 SM3，哈希相关能力仍可用；
  对称加密仍需 `gmssl`。`is_encryption_available()` 会在缺少依赖时返回 False 并显示横幅。

## 六、备份与恢复

- 使用国密安装时，备份**必须包含** `instance/crypto_profile.json` 与 `instance/enc_key`；
- 仅恢复数据库而丢失 profile 会导致 `gm1:` 密文无法解密；
- 恢复后如出现「库内存在 `gm1:` 密文但 profile=intl」，启动日志会红色告警，请恢复 profile 文件。

## 七、与旧版本互操作

- 国际算法：密文与签名格式不变，可降级回 v3.3.4；
- 国密算法：旧版本无法解密 `gm1:` 密文，**不支持直接降级**；如需回到国际算法需重新安装或后续重加密工具；
- 国密 JWT/会话签名仅服务端自验，不影响 `jwt_secret_key` 与内容 API 的请求/响应结构。

## 八、常见问题

**Q：后台提示「加密不可用」？**
A：检查是否安装 `gmssl`，或当前 profile 是否为 `gm`。运行：
```bash
python -c "from app.utils.crypto import is_encryption_available; print(is_encryption_available())"
```

**Q：能否安装后切换算法？**
A：v3.3.5 不支持。切换会导致历史密文不可读，需重新安装或使用后续提供的重加密工具。

**Q：国密会不会影响前台访问速度？**
A：国密仅用于小体量敏感字段与签名，不参与页面缓存键、上传去重等高频摘要，影响可忽略。
