# 管线/评估器可见性与白名单管理（SPEC）

为“推送类别/评估器/writer”增加可见性与白名单控制，避免定制化管线（如 `legou_minigame`、`rok_minigame` 及对应评估器/writer）对普通用户可见。管理员仍可见/可选所有资源，且可在前端调整每个资源的公开程度。

## 0. 背景与目标
- 现状：所有用户在 Admin 前端都能看到全部管线类别/评估器/writer 选项。
- 目标
  - 支持资源级“公开/受限”两档可见性；受限资源仅管理员或白名单用户可见/可选。
  - 管理员可在前端配置可见性与白名单，无需改代码。
  - 后端强制校验，防止未授权用户通过 API/脚本写入受限资源。
- 非目标：暂不实现角色分组/继承、细粒度到单条管线的权限（本轮仅资源类型维度）。

## 1. 术语与范围
- 资源类型（resource_type）
  - `pipeline_class`：管线类别（例：`general_news`、`legou_minigame`、`rok_minigame`）。
  - `evaluator`：评估器 key（例：`news_evaluator`、`legou_minigame_evaluator`、`rok_minigame_evaluator`）。
  - `writer_type`：Writer 类型（例：`email_news`、`feishu_news`、`feishu_legou_game`）。
- 可见性（visibility）：`public`（默认） / `restricted`（需白名单或管理员）。
- 白名单用户：被授权访问某受限资源的用户列表（user_id）。
- “可见/可选”涵盖：前端下拉、列表过滤、创建/编辑管线时的校验。

## 2. 权限模型
- 判定原则
  1) 管理员：忽略可见性限制，始终可见/可选。
  2) 非管理员：资源若为 `public` → 可见；若为 `restricted` → 仅白名单可见。
  3) 未设置规则的资源：向后兼容，视为 `public`。
- 作用范围
  - 列表/下拉：仅返回当前用户可见的资源。
  - 创建/更新管线：校验所选 `pipeline_class`、`evaluator_key`、`writer.type` 均对当前用户可见；否则 403。
  - 管线列表/详情：若所属 `pipeline_class` 对当前用户不可见，列表过滤掉；直接访问详情返回 403（管理员除外）。
- 叠加关系
  - 评估器/Writer 仍受现有“管线类别允许列表”约束（`pipeline_class_evaluators`/`pipeline_class_writers`），可见性校验在此基础上再过滤。
  - 受限 `pipeline_class` 自动影响其下的 UI：若类别不可见，则其下的评估器/Writer 选项不再展示（即使单独是 public）。

## 3. 数据库设计（SQLite）
### 3.1 新表：`resource_visibility_rules`
```sql
CREATE TABLE IF NOT EXISTS resource_visibility_rules (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  resource_type   TEXT NOT NULL,   -- 'pipeline_class' | 'evaluator' | 'writer_type'
  resource_key    TEXT NOT NULL,   -- 对应 key/type
  visibility      TEXT NOT NULL DEFAULT 'public', -- 'public' | 'restricted'
  memo            TEXT,            -- 备注/使用场景
  created_by      INTEGER,         -- users.id
  updated_by      INTEGER,
  created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_rvr_resource
  ON resource_visibility_rules(resource_type, resource_key);
```

### 3.2 新表：`resource_visibility_users`
```sql
CREATE TABLE IF NOT EXISTS resource_visibility_users (
  rule_id     INTEGER NOT NULL,
  user_id     INTEGER NOT NULL,
  created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (rule_id, user_id),
  FOREIGN KEY (rule_id) REFERENCES resource_visibility_rules(id),
  FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_rvu_user ON resource_visibility_users(user_id);
```

### 3.3 初始化与迁移
- 默认为所有现有资源写入 `visibility='public'` 规则，保证兼容。
- 将以下资源设为 `restricted`，白名单初始为空（上线前由管理员在前端配置实际名单）：
  - `pipeline_class`: `legou_minigame`, `rok_minigame`（如存在）。
  - `evaluator`: `legou_minigame_evaluator`, `rok_minigame_evaluator`。
  - `writer_type`: `feishu_legou_game`（若仅用于副玩法）。
- 如未来新增资源，创建时同步写入默认 `public` 规则（或 CLI/后台自动插入），避免“无规则”状态。

## 4. 后端设计（FastAPI）
### 4.1 可见性判定工具
- 在请求生命周期加载“当前用户 + 可见性规则”：
  - 缓存：在进程级缓存规则（按 `resource_type` 分组）30 秒，避免频繁 DB 访问；更新规则时清理缓存。
  - 判定方法 `can_access(resource_type, resource_key, user)`：管理员 → true；无规则 → true；`visibility=public` → true；`restricted` → 检查 `resource_visibility_users` 是否包含 `user.id`。

### 4.2 现有接口拦截/过滤
- `GET /api/pipeline_classes`：非管理员仅返回 `can_access= true` 的记录。
- `GET /api/evaluators`：同上；若传 `pipeline_class` 过滤，则在“类别允许列表”基础上再套 `can_access(evaluator)`.
- `GET /api/writer_types` 或管线表单元数据接口：过滤 `writer_type`。
- `GET /api/pipelines`：非管理员仅返回其可见 `pipeline_class` 的管线；`GET /api/pipelines/{id}` 若不可见则 403。
- `POST/PATCH /api/pipelines`：校验提交的 `pipeline_class`、`evaluator_key`、`writer.type` 均可访问；否则 403。
- CLI/runner 侧（如有通过 API 创建管线）：复用相同校验，防止绕过前端。

### 4.3 管理接口（管理员可见）
- `GET /admin/visibility/rules?resource_type=&keyword=`：列出规则，附带白名单用户列表。
- `POST /admin/visibility/rules`：创建/更新规则，body 包含 `resource_type/resource_key/visibility/memo/whitelist_user_ids`；若规则已存在则更新。
- `PATCH /admin/visibility/rules/{id}`：更新可见性/备注/白名单（幂等覆盖）。
- `DELETE /admin/visibility/rules/{id}`：仅允许删除“未绑定白名单且 visibility=public”的规则；否则需显式改为 public 后再删，避免误删。
- 操作日志：在服务日志中记录 who/what（不存敏感数据）。

### 4.4 辅助接口
- `GET /me/visibility`：返回当前用户可见的资源 key 列表（按 resource_type 分组）及 `reason`（`public`/`whitelist`/`admin`），供前端一次性拿到可见性状态。
- `/me` 可附带 `is_admin`（沿用现有方案），前端可选择只调 `/me/visibility`。

## 5. 前端方案（React + Ant Design）
### 5.1 评估器/推送类别列表内嵌可见性配置
- 不新增独立页面，在现有“评估器管理”和“推送类别”列表中增加列“公开/私有”：
  - 列内容：显示 `public`/`restricted` 状态，受限项标注“私有”，可附带白名单人数（如“私有 · 3 人”）。
  - 支持按可见性筛选，便于管理员快速定位私有项。
- 编辑入口沿用当前“编辑/配置”动作（Drawer/Modal/Form）：
  - 表单新增可见性开关：`公开` / `私有`。
  - 当选择“私有”时展开白名单配置区域：可通过用户搜索接口（支持 id / 邮箱 / 昵称）搜索并添加用户，已选用户以 Tag 列表展示，支持一键删除/批量清空。
  - 备注输入框与其他字段同层，保存时一并提交。
- 保存后列表即时刷新该行的“公开/私有”状态与白名单人数；错误信息（如用户不存在或接口失败）在表单内提示。

### 5.2 业务表单/下拉的可见性控制
- 入口：页面初始化调用 `/me/visibility` 缓存到前端状态。
- 管线新建/编辑
  - `pipeline_class` 下拉仅展示可见项；受限但可见的项加徽标“受限”。
  - 评估器/Writer 下拉：在已有“类别允许列表”过滤基础上，叠加可见性列表。
  - 若用户通过 URL 访问已不可见的管线，页面展示 403 提示并引导联系管理员。
- 其他使用资源下拉的页面（如复制管线、导入配置）同样使用可见性列表。

### 5.3 提示与空态
- 当某类别被设为受限且用户未获授权：相关 Tab/表单直接隐藏；需要“无可选资源”的空态提示（例如“请联系管理员开通访问权限”）。
- 白名单用户看到受限资源时，可在标签旁显示提示 icon（鼠标悬停说明“受限资源，当前账号已被授权”）。

## 6. 运营与迁移
- 上线步骤
  1) 执行 DDL 创建两张表。
  2) 扫描现有资源（`pipeline_classes`、`evaluators`、Writer 类型枚举）批量写入 `public` 规则。
  3) 将 `legou_minigame`/`rok_minigame` 及相关评估器/Writer 更新为 `restricted`，白名单暂为空。
  4) 发布前端 + 后端，管理员在评估器/推送类别的编辑弹层中切换“公开/私有”并补充白名单用户。
- 回滚：若需快速回滚，可在 DB 将所有规则改为 `public`，前端将自动恢复“全可见”。

## 7. 测试要点
- 非管理员
  - 无白名单：看不到 `legou_minigame` 类别与相关评估器/Writer，创建时提交被挡。
  - 被授权：可看到/选择受限资源，提交成功。
- 管理员
  - 始终可见，切换可见性/白名单后 `/me/visibility` 结果更新。
- 接口校验
  - 直接调用 API 试图创建受限管线 → 403。
  - 规则缓存更新：更新规则后，前端重新请求 `/me/visibility` 生效；后端缓存 30s 内自动刷新或主动失效。
- 数据一致性
  - 删除用户后白名单残留：应允许保留，但在判定时跳过不存在用户（或后台定期清理）。
  - 未配置规则的新增资源：默认 public，确保不阻塞。

## 8. 开放问题
- 是否需要“组/团队”维度白名单（当前仅用户列表，后续可扩展 `resource_visibility_groups`）。
- 是否需要到单条管线/来源的更细粒度控制（本轮聚焦资源类型，未来如有需求可在此模型上增 `resource_type=pipeline`）。
- 白名单过长时的性能：当前表结构适合百级用户；若增长需引入缓存或 Redis Set。
