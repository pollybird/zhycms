# 数据库设计

本文档描述核心数据表分组、实体关系、`site_id` 站群隔离规则与迁移版本对照。
ER 图由 `scripts/generate_er_diagram.py` 从 SQLAlchemy metadata 生成，可用 `--check` 校验：

```bash
python scripts/generate_er_diagram.py          # 更新本文 ER 图
python scripts/generate_er_diagram.py --check  # CI 校验文档是否过期
```

> 仅覆盖 `app/models` 的核心表。插件表（如 `member_*`、`product_*`）仅在插件启用时导入 metadata，不在本图内。

## 一、表分组

| 域 | 表 | 说明 |
| --- | --- | --- |
| 站群与运维 | `sites` `site_domains` `site_jobs` `site_metric_snapshots` `site_recycle_bin` `backup_records` `webhook_subscriptions` `webhook_events` | 站点注册、附加域名、异步任务、指标快照、回收站、备份与 Webhook |
| 内容与构建器 | `columns` `column_fields` `column_field_values` `column_translations` `articles` `article_field_values` `article_translations` `article_versions` `fragments` `fragment_groups` `fragment_translations` `uploaded_files` `search_index` `builder_pages` `builder_revisions` | 栏目/文章/碎片/上传/搜索/可视化构建 |
| 用户与权限 | `users` `roles` `permissions` `role_permissions` `user_roles` `user_column_permissions` `user_site_permissions` `login_logs` `audit_logs` | RBAC、栏目/站点级授权、登录与审计 |
| 系统设置 | `settings` | 站点/全局键值配置（敏感键加密存储） |

## 二、ER 图

<!-- BEGIN:ER -->
#### 站群与运维

```mermaid
erDiagram
    backup_records {
        INTEGER id PK
        VARCHAR255 filename
        INTEGER file_size
        VARCHAR16 trigger
        VARCHAR16 backup_type
        VARCHAR16 db_type
        VARCHAR255 remark
        VARCHAR16 status
        TEXT error_msg
        INTEGER created_by FK
        DATETIME created_at
        DATETIME expired_at
    }
    site_domains {
        INTEGER id PK
        INTEGER site_id FK
        VARCHAR255 domain
        DATETIME created_at
    }
    site_jobs {
        INTEGER id PK
        INTEGER site_id
        VARCHAR32 job_type
        VARCHAR16 status
        INTEGER progress
        VARCHAR255 message
        TEXT payload_json
        INTEGER created_by
        DATETIME created_at
        DATETIME updated_at
    }
    site_metric_snapshots {
        INTEGER id PK
        INTEGER site_id
        DATE date
        INTEGER article_count
        INTEGER view_count
        INTEGER cache_entries
        BIGINT disk_bytes
        DATETIME created_at
    }
    site_recycle_bin {
        INTEGER id PK
        INTEGER site_id
        VARCHAR100 slug
        VARCHAR100 name
        INTEGER deleted_by
        DATETIME deleted_at
        DATETIME purge_at
        DATETIME restored_at
        TEXT snapshot_json
    }
    sites {
        INTEGER id PK
        VARCHAR100 name
        VARCHAR100 slug
        VARCHAR255 domain
        VARCHAR100 subdomain
        VARCHAR16 status
        VARCHAR64 theme
        BOOLEAN is_default
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        INTEGER sort_order
        BOOLEAN is_deleted
        DATETIME created_at
        DATETIME updated_at
    }
    webhook_events {
        INTEGER id PK
        INTEGER subscription_id FK
        INTEGER site_id
        VARCHAR64 event_type
        TEXT payload_json
        VARCHAR16 status
        INTEGER attempts
        DATETIME next_retry_at
        INTEGER last_status_code
        TEXT last_error
        VARCHAR64 replay_id
        DATETIME created_at
        DATETIME delivered_at
    }
    webhook_subscriptions {
        INTEGER id PK
        INTEGER site_id
        VARCHAR500 url
        TEXT secret_enc
        TEXT events
        BOOLEAN enabled
        DATETIME created_at
        DATETIME updated_at
    }
    sites ||--o{ site_domains : "site_id"
    webhook_subscriptions ||--o{ webhook_events : "subscription_id"
```

#### 内容与构建器

```mermaid
erDiagram
    article_field_values {
        INTEGER id PK
        INTEGER article_id FK
        INTEGER field_id FK
        TEXT value
        DATETIME created_at
        DATETIME updated_at
    }
    article_translations {
        INTEGER id PK
        INTEGER article_id FK
        VARCHAR10 locale
        VARCHAR255 title
        TEXT summary
        TEXT content
        TEXT content_md
        VARCHAR16 content_format
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        DATETIME created_at
        DATETIME updated_at
    }
    article_versions {
        INTEGER id PK
        INTEGER article_id FK
        INTEGER version_no
        VARCHAR255 title
        TEXT summary
        VARCHAR255 cover
        TEXT content
        VARCHAR64 author
        VARCHAR128 source
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        VARCHAR16 status_snapshot
        TEXT custom_fields_json
        VARCHAR255 note
        INTEGER created_by FK
        DATETIME created_at
    }
    articles {
        INTEGER id PK
        INTEGER site_id
        INTEGER column_id FK
        VARCHAR255 title
        TEXT summary
        VARCHAR255 cover
        TEXT content
        TEXT content_md
        VARCHAR16 content_format
        VARCHAR64 author
        VARCHAR128 source
        INTEGER sort_order
        BOOLEAN is_enabled
        BOOLEAN is_deleted
        INTEGER viewed
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        VARCHAR16 status
        VARCHAR500 reject_reason
        INTEGER reviewed_by FK
        DATETIME reviewed_at
        INTEGER created_by FK
        INTEGER updated_by FK
        DATETIME published_at
        DATETIME created_at
        DATETIME updated_at
    }
    builder_pages {
        INTEGER id PK
        INTEGER site_id
        VARCHAR16 scope
        INTEGER column_id FK
        VARCHAR100 name
        VARCHAR16 status
        TEXT draft_json
        TEXT published_json
        DATETIME published_at
        INTEGER author_id FK
        DATETIME created_at
        DATETIME updated_at
    }
    builder_revisions {
        INTEGER id PK
        INTEGER page_id FK
        TEXT data_json
        VARCHAR255 note
        INTEGER author_id FK
        DATETIME created_at
    }
    column_field_values {
        INTEGER id PK
        INTEGER column_id FK
        INTEGER field_id FK
        TEXT value
        DATETIME created_at
        DATETIME updated_at
    }
    column_fields {
        INTEGER id PK
        INTEGER column_id FK
        VARCHAR100 label
        VARCHAR100 field_key
        VARCHAR32 field_type
        BOOLEAN is_required
        BOOLEAN is_frontend_visible
        INTEGER sort_order
        VARCHAR255 allowed_exts
        INTEGER max_size
        TEXT default_value
        BOOLEAN is_deleted
        DATETIME created_at
        DATETIME updated_at
    }
    column_translations {
        INTEGER id PK
        INTEGER column_id FK
        VARCHAR10 locale
        VARCHAR100 name
        TEXT summary
        TEXT page_content
        TEXT page_content_md
        VARCHAR16 page_content_format
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        DATETIME created_at
        DATETIME updated_at
    }
    columns {
        INTEGER id PK
        INTEGER site_id
        VARCHAR100 name
        VARCHAR100 slug
        INTEGER parent_id FK
        VARCHAR16 type
        TEXT summary
        INTEGER sort_order
        BOOLEAN is_enabled
        BOOLEAN is_deleted
        BOOLEAN member_only
        TEXT page_content
        TEXT page_content_md
        VARCHAR16 page_content_format
        INTEGER page_size
        VARCHAR255 link_url
        VARCHAR16 link_target
        VARCHAR16 parent_mode
        VARCHAR64 list_template
        VARCHAR64 detail_template
        VARCHAR64 page_template
        VARCHAR255 seo_title
        VARCHAR255 seo_keywords
        VARCHAR500 seo_description
        DATETIME created_at
        DATETIME updated_at
    }
    fragment_groups {
        INTEGER id PK
        VARCHAR64 name
        INTEGER sort_order
        BOOLEAN is_deleted
        DATETIME created_at
        DATETIME updated_at
    }
    fragment_translations {
        INTEGER id PK
        INTEGER fragment_id FK
        VARCHAR10 locale
        VARCHAR100 name
        TEXT value
        DATETIME created_at
        DATETIME updated_at
    }
    fragments {
        INTEGER id PK
        INTEGER site_id
        INTEGER group_id FK
        VARCHAR100 name
        VARCHAR100 slug
        VARCHAR32 field_type
        TEXT value
        TEXT value_md
        VARCHAR16 value_format
        BOOLEAN is_enabled
        BOOLEAN is_deleted
        INTEGER sort_order
        DATETIME created_at
        DATETIME updated_at
    }
    search_index {
        INTEGER article_id PK
        DATETIME indexed_at
        VARCHAR64 content_hash
    }
    uploaded_files {
        INTEGER id PK
        INTEGER site_id
        VARCHAR255 original_name
        VARCHAR255 stored_name
        VARCHAR16 storage
        VARCHAR512 url
        INTEGER file_size
        INTEGER compressed_size
        VARCHAR128 mime_type
        VARCHAR32 ext
        VARCHAR64 content_hash
        VARCHAR16 kind
        INTEGER width
        INTEGER height
        VARCHAR512 thumb_url
        VARCHAR255 thumb_path
        INTEGER uploader_id FK
        DATETIME created_at
        INTEGER ref_count
    }
    articles ||--o{ article_field_values : "article_id"
    articles ||--o{ article_translations : "article_id"
    articles ||--o{ article_versions : "article_id"
    builder_pages ||--o{ builder_revisions : "page_id"
    column_fields ||--o{ article_field_values : "field_id"
    column_fields ||--o{ column_field_values : "field_id"
    columns ||--o{ articles : "column_id"
    columns ||--o{ builder_pages : "column_id"
    columns ||--o{ column_field_values : "column_id"
    columns ||--o{ column_fields : "column_id"
    columns ||--o{ column_translations : "column_id"
    columns ||--o{ columns : "parent_id"
    fragment_groups ||--o{ fragments : "group_id"
    fragments ||--o{ fragment_translations : "fragment_id"
```

#### 用户与权限

```mermaid
erDiagram
    audit_logs {
        INTEGER id PK
        INTEGER site_id
        INTEGER user_id FK
        VARCHAR64 username
        VARCHAR64 nickname
        VARCHAR64 ip
        VARCHAR255 user_agent
        VARCHAR32 op_type
        VARCHAR32 module
        VARCHAR64 target_id
        VARCHAR255 target_name
        TEXT detail
        DATETIME created_at
    }
    login_logs {
        INTEGER id PK
        VARCHAR64 username
        INTEGER user_id FK
        VARCHAR64 ip
        VARCHAR64 city
        VARCHAR255 user_agent
        VARCHAR16 result
        VARCHAR255 message
        INTEGER site_id FK
        DATETIME created_at
    }
    permissions {
        INTEGER id PK
        VARCHAR128 code
        VARCHAR64 name
        VARCHAR255 description
        VARCHAR64 group
        DATETIME created_at
    }
    role_permissions {
        INTEGER id PK
        INTEGER role_id FK
        VARCHAR128 permission_code FK
        DATETIME created_at
    }
    roles {
        INTEGER id PK
        VARCHAR64 code
        VARCHAR64 name
        VARCHAR255 description
        BOOLEAN is_system
        BOOLEAN is_deleted
        DATETIME created_at
        DATETIME updated_at
    }
    user_column_permissions {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER column_id FK
        BOOLEAN can_review
        BOOLEAN can_publish
        DATETIME created_at
    }
    user_roles {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER role_id FK
        INTEGER site_id FK
        DATETIME created_at
    }
    user_site_permissions {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER site_id FK
        BOOLEAN can_review
        BOOLEAN can_publish
        DATETIME created_at
    }
    users {
        INTEGER id PK
        VARCHAR64 username
        VARCHAR64 nickname
        VARCHAR255 password_hash
        VARCHAR128 email
        DATETIME last_login_at
        VARCHAR64 last_login_ip
        BOOLEAN is_super
        BOOLEAN is_active_flag
        BOOLEAN is_deleted
        INTEGER login_fail_count
        DATETIME locked_until
        VARCHAR64 last_login_city
        DATETIME created_at
        DATETIME updated_at
    }
    permissions ||--o{ role_permissions : "permission_code"
    roles ||--o{ role_permissions : "role_id"
    roles ||--o{ user_roles : "role_id"
    users ||--o{ audit_logs : "user_id"
    users ||--o{ login_logs : "user_id"
    users ||--o{ user_column_permissions : "user_id"
    users ||--o{ user_roles : "user_id"
    users ||--o{ user_site_permissions : "user_id"
```

#### 系统设置

```mermaid
erDiagram
    settings {
        INTEGER id PK
        INTEGER site_id
        VARCHAR64 key
        TEXT value
        VARCHAR255 description
        DATETIME updated_at
    }
```

**跨域外键**：`article_versions.created_by → users.id`、`articles.created_by → users.id`、`articles.reviewed_by → users.id`、`articles.updated_by → users.id`、`backup_records.created_by → users.id`、`builder_pages.author_id → users.id`、`builder_revisions.author_id → users.id`、`login_logs.site_id → sites.id`、`uploaded_files.uploader_id → users.id`、`user_column_permissions.column_id → columns.id`、`user_roles.site_id → sites.id`、`user_site_permissions.site_id → sites.id`
<!-- END:ER -->

## 三、站群隔离规则（`site_id`）

- 内容表（`columns` / `articles` / `fragments` / `builder_pages` / `uploaded_files` 等）均带 `site_id`，查询默认按当前站点过滤；
- 默认站点 `site_id = 0`，新装由 `Site.ensure_default()` 幂等补齐；
- 全局配置写入 `site_id = 0`，站点级覆盖使用 `Setting.set_site_override()`；
- 跨站读取必须显式调用 `*_for_site()` 或带 `site_id` 条件，禁止无站点条件的全表查询；
- `user_roles` / `user_site_permissions` 的站点维度决定后台可切换站点，超管不受限。

## 四、关键索引与约束

| 表 | 约束/索引 | 目的 |
| --- | --- | --- |
| `users` | `username` 唯一 | 登录唯一性 |
| `sites` | `domain` 唯一；`subdomain` 普通索引（按域名作用域校验） | 多站点域名解析 |
| `site_domains` | `domain` 唯一；`site_id` 索引 + 级联删除 | 单站多独立域名 |
| `columns` | `slug` + `site_id` 唯一 | 伪静态 URL 唯一 |
| `articles` | `column_id` 外键；`site_id` 索引 | 栏目文章查询 |
| `settings` | `(key, site_id)` 唯一 | 键值配置 |
| `webhook_events` | `subscription_id` 外键；状态/时间索引 | 到期事件投递 |
| `search_index` | 内容定位索引 | 搜索兜底 |

## 五、迁移版本对照

| 迁移 | 版本 | 主要内容 |
| --- | --- | --- |
| `0021` | v3.3.4 | 新增 `site_domains`；`sites.subdomain` 唯一索引改普通索引 |
| `0020` | v3.2.12 | 新增 `webhook_subscriptions` / `webhook_events` |
| `0019` | v3.2.9 | 会员短信验证码 `fail_count`（未装插件自动跳过） |
| `0018` | v3.2.8 | 新增 `site_jobs` / `site_recycle_bin` |
| `0017` | v3.2.7 | 新增 `site_metric_snapshots` |
| `0016` | v3.2.6 | `login_logs.site_id` |
| `0015` | v3.2.3 | `user_roles.site_id` + 唯一约束站点化 |
| `0014` | v3.2.2 | 教程/构建/上传/第三方绑定补 `site_id` |
| `0012` | v3.2.0 | 站点注册表 + 内容表 `site_id` 维度列 |

> v3.3.5 **无数据库迁移**（仍为 `0021`）；国密配置走 `instance/crypto_profile.json` 与 `settings.crypto_profile` 键值。

## 六、备份与恢复

- SQLite：直接复制 `instance/zhycms.db`；
- MySQL / PostgreSQL / PolarDB：`mysqldump` / `pg_dump`；
- openGauss / KingbaseES：使用各自 `gs_dump` / `sys_dump`；
- 达梦 DM8：`dexp` / `dimp`；
- 使用国密算法安装时，备份必须包含 `instance/crypto_profile.json` 与 `instance/enc_key`，否则国密密文无法解密（见 [CRYPTO.md](CRYPTO.md)）。
