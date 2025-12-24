# ROK 副玩法新游管线 SPEC

设计一条与现有 `legou_minigame` 同流程的管线类别，使用独立的评估器（仅提示词不同）输出结果；同时确保同一资讯可被多个评估器分别评分且不互相覆盖。

## 1. 目标与范围
- 新增管线类别 “ROK 副玩法新游”，沿用小游戏来源/Writer/投递链路。
- 引入新的评估器 `rok_minigame_evaluator`，与 `legou_minigame_evaluator` 并存。
- 调整数据模型让评估结果带评估器标签（Review + 分数），避免不同评估器覆盖。
- 更新种子/允许列表/前后端配置，便于 Admin/Runner/Writer 选择并运行该管线。
- 迁移方案覆盖旧库数据回填、上线与回滚路径。

非目标：不新增采集器、不改投递协议、不做 Play Store 爬取。

## 2. 命名与适用范围
- **管线类别**：`rok_minigame`（label_zh=“ROK 副玩法新游”）
- **评估器**：`rok_minigame_evaluator`（提示词与乐狗版不同，目标是仅针对作为 ROK 的副玩法契合度评估）
- **来源/类别**：沿用 `game_yt` + 现有 YouTube 小游戏源。
- **指标**：使用 `rok_fit`（同定义）。
- **Writer 类型**：复用 `feishu_legou_game`

## 3. 数据库设计
### 3.1 管线类别与允许表
- `pipeline_classes` 插入：
  - (`rok_minigame`, `ROK 副玩法新游`, `ROK 副玩法新游推荐`, enabled=1)
- `pipeline_class_categories`：绑定 `game_yt`。
- `pipeline_class_evaluators`：`rok_minigame` → `rok_minigame_evaluator`。
- `pipeline_class_writers`：`rok_minigame` → `feishu_legou_game`（若增加别名则再插入别名）。
- `pipelines`：创建新管线时要求 `pipeline_class_id` 指向上述记录，`evaluator_key` 默认 `rok_minigame_evaluator`。

### 3.2 评估器与指标
- `evaluators` 插入/更新：
  - key=`rok_minigame_evaluator`，label_zh=“ROK 副玩法评估器”，description=“ROK 副玩法新游评估”，prompt 填入新提示词。
- `evaluator_metrics`：仅允许 `rok_cod_fit`（对应该指标的 id）。
- 若需要区分提示词版本，使用 `evaluators.prompt` 保存完整模板，保持 `ai_evaluate.py --evaluator-key` 可导出。

### 3.3 评分表多评估器化（核心改动）
为防止不同评估器写入同一 `info_id` 覆盖：
- `info_ai_scores` 增加列 `evaluator_key TEXT NOT NULL DEFAULT 'news_evaluator'`。
- 主键改为 `(info_id, evaluator_key, metric_id)`；若无法直接改主键，采用新表替换：
  ```sql
  CREATE TABLE info_ai_scores_v2 (
    info_id       INTEGER NOT NULL,
    evaluator_key TEXT NOT NULL DEFAULT 'news_evaluator',
    metric_id     INTEGER NOT NULL,
    score         INTEGER NOT NULL,
    created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (info_id, evaluator_key, metric_id),
    FOREIGN KEY (info_id) REFERENCES info(id),
    FOREIGN KEY (metric_id) REFERENCES ai_metrics(id)
  );
  CREATE INDEX idx_info_ai_scores_info_eval ON info_ai_scores_v2(info_id, evaluator_key);
  CREATE INDEX idx_info_ai_scores_eval_metric ON info_ai_scores_v2(evaluator_key, metric_id);
  ```
- 数据迁移示例：
  ```sql
  INSERT INTO info_ai_scores_v2 (info_id, evaluator_key, metric_id, score, created_at, updated_at)
  SELECT s.info_id,
         COALESCE(r.evaluator_key, 'news_evaluator') AS evaluator_key,
         s.metric_id, s.score, s.created_at, s.updated_at
  FROM info_ai_scores AS s
  LEFT JOIN info_ai_review AS r ON r.info_id = s.info_id;
  ```
  然后重命名表/索引：`ALTER TABLE info_ai_scores RENAME TO info_ai_scores_old; ALTER TABLE info_ai_scores_v2 RENAME TO info_ai_scores;`，重建索引并删除旧表。
- `info_ai_review`：确保存在 `evaluator_key` 列，主键或唯一索引覆盖 `(info_id, evaluator_key)`；若旧库仍以 `info_id` 为主键，需要用同样的“新表替换”方式迁移。

### 3.4 管线模板（示例）
- `pipelines`: `name=rok-minigame-daily`, `pipeline_class_id=<rok_minigame_id>`, `evaluator_key=rok_minigame_evaluator`, `enabled=0`, `debug_enabled=1`（先灰度）。
- `pipeline_filters`: `all_categories=0`, `categories_json=["game_yt"]`, `include_src_json=[]`。
- `pipeline_writers`: `type=feishu_legou_game`, `hours=48`, `limit_per_category="5"`, `per_source_cap=3`, `weights_json={"rok_cod_fit":1}`。
- `pipeline_deliveries_feishu`: 复用现有卡片模板，`title_tpl="${date_zh} ROK 副玩法新游推荐"`。

## 4. 后端改动
### 4.1 Evaluator (`news-collector/evaluator/ai_evaluate.py`)
- 支持 `rok_minigame_evaluator` 的默认 seed，允许指标仅 `rok_cod_fit`。
- 写入评分时带上 `evaluator_key`：
  - `info_ai_scores` 插入/更新增加列。
  - `info_ai_review` 以 `(info_id, evaluator_key)` 冲突更新。
- `load_allowed_metric_keys`/`load_active_metrics` 兼容 evaluator → metric 映射，若 `pipeline_id` 提供仍按管线权重过滤。
- `--exportprompt` 支持新评估器导出提示词。
- 评估任务的幂等与独立：`fetch_candidates` 仅按当前 `evaluator_key` 判断“是否已评估”，不因其他评估器存在记录而跳过；同一资讯可被多个评估器各自写入一条 review + 多条 score。

### 4.2 Writer
- `feishu_legou_game_writer.py`：
  - 读取 `PIPELINE_EVALUATOR_KEY`（已由 runner 传入），查询 `info_ai_review` 与 `info_ai_scores` 时同时按 `evaluator_key` 过滤。
  - 若后续增加别名 writer_type，runner 调度映射到同一脚本。
- `email_writer.py` / `feishu_writer.py`：
  - 加载评分时增加 `info_ai_scores.evaluator_key = <pipeline_evaluator_key>` 条件，避免拿到其他评估器的分数。
  - 兼容无该列时的降级提示（保持旧库可读但不支持多评估器）。

### 4.3 Runner / 调度
- `pipeline_runner.py`：
  - 在 `pipeline_class_writers`/`pipeline_class_evaluators` allowlist 中加入新类别。
  - 若使用 writer 别名，增加 type → 脚本映射。
  - 继续将 `PIPELINE_EVALUATOR_KEY=<pipeline.evaluator_key>` 注入 writer 环境。
  - evaluate 步骤一律使用当前管线的 `evaluator_key` 调用 AI；即便已有其他评估器的结果也不跳过，确保缺失的评估器会被补齐。
- Cron/自动脚本无需额外改动（按管线开启后即可并行运行）。

### 4.4 Admin / API
- `pipeline_admin.py` 和后端 API：
  - 列出/创建/导入导出时包含 `rok_minigame` 类别与 `rok_minigame_evaluator`。
  - 允许新类别的 writer 类型（与 legou_minigame 同集）。
  - metrics 选项受 `evaluator_metrics` 控制，仅暴露 `rok_cod_fit`。
- 前端 PipelineForm：
  - options.pipeline_classes 中新增该类别；切换到该类时 metrics 下拉/默认权重仅剩 `rok_cod_fit`。
  - 评估器下拉包含新项；回显时按 `pipeline.evaluator_key` 预选。
  - 不影响现有 legou_minigame 配置。

### 4.5 前端「所有资讯」AI 指标切换
- 需求：在资讯列表的 AI 指标弹窗（“AI指标详情”）增加评估器下拉，可切换查看不同 evaluator 的评分/评语。
- API/后端：
  - `GET /api/infos/<id>/ai`（或现有接口）增加查询参数 `evaluator_key`，默认 `news_evaluator`。
  - 响应结构保持不变，但取 `info_ai_review` + `info_ai_scores` 时按 `evaluator_key` 过滤；当切换到 `rok_minigame_evaluator` 时仅返回该评估器的数据；无数据返回空/提示“暂无该评估器结果”。
  - 列出可选 evaluator：可在 `/api/evaluators` 返回 active 列表，或在 info 详情接口附带 `available_evaluators`（从 `info_ai_review`/`info_ai_scores` 已存在的 evaluator_key 去重）。
- 前端 UI：
  - 在弹窗顶部（标题或评分旁）增加下拉选择 `evaluator_key`，默认当前管线/全局默认（news）。
  - 切换下拉后重新请求接口并刷新指标表/总分/更新时间/评语。
  - 若所选评估器无数据，展示空态和提示“该评估器无结果”，并可切回其他选项。
  - 文案与 key 显示：使用 `evaluators.label_zh` + key。

## 5. 迁移与上线步骤
1) **DDL**：创建 `info_ai_scores_v2`、回填数据、重命名表；校验/迁移 `info_ai_review` 复合主键；添加新索引。  
2) **Seed/配置**：插入 `rok_minigame` 相关记录到 `pipeline_classes`、`pipeline_class_categories`、`pipeline_class_evaluators`、`pipeline_class_writers`；在 `evaluators` 写入提示词与指标映射。  
3) **代码发布**：更新 evaluator、writer、runner、后端 API/CLI、前端 Admin。  
4) **灰度**：新建 `rok-minigame-daily` 管线 `enabled=0, debug_enabled=1` 先跑单次，确认 `info_ai_scores`/`info_ai_review` 记录包含正确的 `evaluator_key` 且未覆盖旧评估数据。  
5) **正式开启**：打开 `enabled`/关闭 `debug`，加入定时任务。  
6) **回滚**：关闭管线；如需退回单评估器模型，可保留新列/表不再写入，或在离线维护窗口删除新表/恢复旧表（需提前备份 DB）。

## 6. 验收与测试
- 单元/集成：
  - `ai_evaluate --dry-run --evaluator-key rok_minigame_evaluator` 返回含 `rok_cod_fit` 的 JSON，并写入带 evaluator_key 的评分。
  - Writer 查询时仅读取对应 `evaluator_key` 的分数；切换 evaluator_key 后输出不同结果。
- 迁移校验：
  - `PRAGMA table_info(info_ai_scores)` 显示新列；`SELECT COUNT(*)` 对比迁移前后行数一致。
  - 同一 `info_id` 可存在两条不同 `evaluator_key` 的记录（review + scores）。
- 端到端：
  - 手动跑 `pipeline_runner --id <rok_pipeline>`，生成 Markdown 并在日志中看到 `evaluator=rok_minigame_evaluator`，卡片内容与 legou 版本逻辑一致但评分来源正确。
