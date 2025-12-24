from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
DEFAULT_DB = DATA_DIR / "info.db"
DEFAULT_EVALUATOR_KEY = "news_evaluator"

ROK_MINIGAME_PROMPT = """<<SYS>>
你是一名游戏策划与市场分析师，负责为《万国觉醒》（ROK）等中重度 SLG 设计“副玩法/联动活动”创意。你需要从视频/文章等素材中判断某个小游戏是否适合改造成 ROK 的副玩法，并给出中文打分与理由。
- 评分越高代表越容易改造成 ROK 副玩法，能与主线题材、数值节奏、社交/同盟体系产生协同。
- 若素材与游戏玩法无关、缺少可迁移的核心循环或有明显版权/合规风险，应给低分并说明原因。
- 所有输出使用简洁中文。
<<USER>>
请阅读以下素材信息并完成评估：

标题：{{title}}
来源：{{source}}
发布时间：{{publish}}
正文/视频摘要：
{{detail}}

评估要求：
- 仅按下列维度给 1-5 分整数，其他维度不要打分。
- 评分需结合 ROK 场景，关注题材契合度、玩法可迁移性、与同盟/社交/数值节奏的融合潜力。
- “一句话评价”需点明为什么（不）适合作为 ROK 副玩法。

维度列表：
{{metrics_block}}

请只输出 1 段 JSON，包含所有必填字段：
{{schema_example}}
"""

DEFAULT_METRICS: Tuple[Tuple[str, str, str, float, int], ...] = (
    ("rok_cod_fit", "ROK/COD 副玩法结合可能性", "5-高度可行；3-有限可行；1-不合适", 1.0, 10),
    ("timeliness", "时效性", "5-当天/最新；3-一月内或时间无关（长期有价值）；1-过时", 0.14, 10),
    ("game_relevance", "游戏相关性", "5-核心聚焦游戏议题/数据/案例；3-泛娱乐与游戏相关；1-无关", 0.20, 20),
    ("mobile_game_relevance", "手游相关性", "5-聚焦手游（产品/发行/买量/市场数据）；3-部分相关；1-无关", 0.09, 30),
    ("ai_relevance", "AI相关性", "5-模型/算法/评测/标杆案例；3-泛AI应用；1-无关", 0.14, 40),
    ("tech_relevance", "科技相关性", "5-芯片/云/硬件/基础设施；3-泛科技商业动态；1-无关", 0.11, 50),
    ("quality", "文章质量", "5-结构严谨数据充分；3-结构一般信息适中；1-水文/缺依据", 0.13, 60),
    ("insight", "洞察力", "5-罕见且深刻的观点/关联/因果；3-常见分析；1-无洞见", 0.08, 70),
    ("depth", "深度", "5-分层拆解背景充分逻辑完整；3-覆盖关键事实；1-浅尝辄止", 0.06, 80),
    ("novelty", "新颖度", "5-罕见消息或独到观点；3-常见进展/整合；1-无新意", 0.05, 90),
)


def _table_columns(conn: sqlite3.Connection, table: str) -> list[tuple]:
    try:
        return conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.OperationalError:
        return []


def _pk_columns(rows: Iterable[tuple]) -> list[str]:
    return [str(row[1]) for row in rows if len(row) >= 6 and int(row[5] or 0) > 0]


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(str(row[1]) == column for row in _table_columns(conn, table))


def migrate_info_ai_review(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "info_ai_review")
    if cols:
        pk_cols = set(_pk_columns(cols))
        has_eval = any(str(row[1]) == "evaluator_key" for row in cols)
        if has_eval and pk_cols == {"info_id", "evaluator_key"}:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_info_ai_review_info_eval ON info_ai_review (info_id, evaluator_key)"
            )
            return
    conn.execute("DROP TABLE IF EXISTS info_ai_review_v2")
    conn.execute(
        """
        CREATE TABLE info_ai_review_v2 (
            info_id       INTEGER NOT NULL,
            evaluator_key TEXT NOT NULL DEFAULT 'news_evaluator',
            final_score   REAL    NOT NULL DEFAULT 0.0,
            ai_comment    TEXT    NOT NULL,
            ai_summary    TEXT    NOT NULL,
            ai_key_concepts TEXT,
            ai_summary_long TEXT,
            raw_response  TEXT,
            created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (info_id, evaluator_key),
            FOREIGN KEY (info_id) REFERENCES info(id)
        )
        """
    )
    has_old = bool(cols)
    if has_old:
        col_names = {str(row[1]) for row in cols}
        has_concepts = "ai_key_concepts" in col_names
        has_summary_long = "ai_summary_long" in col_names
        has_eval_col = "evaluator_key" in col_names
        conn.execute(
            f"""
            INSERT INTO info_ai_review_v2 (
                info_id, evaluator_key, final_score, ai_comment, ai_summary,
                ai_key_concepts, ai_summary_long, raw_response, created_at, updated_at
            )
            SELECT
                info_id,
                COALESCE({'evaluator_key' if has_eval_col else f"'{DEFAULT_EVALUATOR_KEY}'"}, '{DEFAULT_EVALUATOR_KEY}'),
                COALESCE(final_score, 0.0),
                COALESCE(ai_comment, ''),
                COALESCE(ai_summary, ''),
                {"ai_key_concepts" if has_concepts else "NULL"},
                {"ai_summary_long" if has_summary_long else "NULL"},
                raw_response,
                created_at,
                updated_at
            FROM info_ai_review
            """
        )
        conn.execute("ALTER TABLE info_ai_review RENAME TO info_ai_review_old")
    conn.execute("ALTER TABLE info_ai_review_v2 RENAME TO info_ai_review")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_info_ai_review_info_eval ON info_ai_review (info_id, evaluator_key)"
    )
    if has_old:
        try:
            conn.execute("DROP TABLE info_ai_review_old")
        except Exception:
            pass
    conn.commit()


def migrate_info_ai_scores(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "info_ai_scores")
    if cols:
        pk_cols = set(_pk_columns(cols))
        has_eval = any(str(row[1]) == "evaluator_key" for row in cols)
        if has_eval and pk_cols == {"info_id", "evaluator_key", "metric_id"}:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_info_ai_scores_info_eval ON info_ai_scores (info_id, evaluator_key)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_info_ai_scores_eval_metric ON info_ai_scores (evaluator_key, metric_id)"
            )
            return
    conn.execute("DROP TABLE IF EXISTS info_ai_scores_v2")
    conn.execute(
        """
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
        )
        """
    )
    has_old = bool(cols)
    if has_old:
        col_names = {str(row[1]) for row in cols}
        has_eval_col = "evaluator_key" in col_names
        has_created = "created_at" in col_names
        has_updated = "updated_at" in col_names
        review_has_eval = _has_column(conn, "info_ai_review", "evaluator_key")
        if has_eval_col:
            conn.execute(
                f"""
                INSERT INTO info_ai_scores_v2 (info_id, evaluator_key, metric_id, score, created_at, updated_at)
                SELECT info_id, evaluator_key, metric_id, score,
                       {"created_at" if has_created else "CURRENT_TIMESTAMP"},
                       {"updated_at" if has_updated else "CURRENT_TIMESTAMP"}
                FROM info_ai_scores
                """
            )
        else:
            conn.execute(
                f"""
                INSERT INTO info_ai_scores_v2 (info_id, evaluator_key, metric_id, score, created_at, updated_at)
                SELECT s.info_id,
                       COALESCE(r.evaluator_key, '{DEFAULT_EVALUATOR_KEY}') AS evaluator_key,
                       s.metric_id,
                       s.score,
                       {"s.created_at" if has_created else "CURRENT_TIMESTAMP"},
                       {"s.updated_at" if has_updated else "CURRENT_TIMESTAMP"}
                FROM info_ai_scores AS s
                {"LEFT JOIN info_ai_review AS r ON r.info_id = s.info_id" if review_has_eval else ""}
                """
            )
        conn.execute("ALTER TABLE info_ai_scores RENAME TO info_ai_scores_old")
    conn.execute("ALTER TABLE info_ai_scores_v2 RENAME TO info_ai_scores")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_info_ai_scores_info_eval ON info_ai_scores (info_id, evaluator_key)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_info_ai_scores_eval_metric ON info_ai_scores (evaluator_key, metric_id)"
    )
    if has_old:
        try:
            conn.execute("DROP TABLE info_ai_scores_old")
        except Exception:
            pass
    conn.commit()


def ensure_ai_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_metrics (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            key            TEXT NOT NULL UNIQUE,
            label_zh       TEXT NOT NULL,
            rate_guide_zh  TEXT,
            default_weight REAL,
            active         INTEGER NOT NULL DEFAULT 1,
            sort_order     INTEGER NOT NULL DEFAULT 0,
            created_at     TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at     TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_metrics_active
        ON ai_metrics (active, sort_order)
        """
    )
    migrate_info_ai_review(conn)
    migrate_info_ai_scores(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS evaluators (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            key          TEXT NOT NULL UNIQUE,
            label_zh     TEXT NOT NULL,
            description  TEXT,
            prompt       TEXT,
            active       INTEGER NOT NULL DEFAULT 1,
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at   TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS evaluator_metrics (
            evaluator_id INTEGER NOT NULL,
            metric_id    INTEGER NOT NULL,
            PRIMARY KEY (evaluator_id, metric_id),
            FOREIGN KEY (evaluator_id) REFERENCES evaluators(id) ON DELETE CASCADE,
            FOREIGN KEY (metric_id) REFERENCES ai_metrics(id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_evaluator_metrics_eval ON evaluator_metrics (evaluator_id)")
    eval_cols = {row[1] for row in conn.execute("PRAGMA table_info(evaluators)").fetchall()}
    if "prompt" not in eval_cols:
        conn.execute("ALTER TABLE evaluators ADD COLUMN prompt TEXT")
    if "active" not in eval_cols:
        conn.execute("ALTER TABLE evaluators ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    existing = {row[0] for row in conn.execute("SELECT key FROM ai_metrics")}
    to_insert = [row for row in DEFAULT_METRICS if row[0] not in existing]
    if to_insert:
        conn.executemany(
            """
            INSERT INTO ai_metrics (key, label_zh, rate_guide_zh, default_weight, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            to_insert,
        )
    seed_defs = (
        ("news_evaluator", "资讯评估器", "通用资讯评估", ""),
        ("legou_minigame_evaluator", "乐狗副玩法评估器", "乐狗 YouTube 副玩法评估", ""),
        ("rok_minigame_evaluator", "ROK 副玩法评估器", "ROK 副玩法新游评估", ROK_MINIGAME_PROMPT),
    )
    for key, label, desc, prompt in seed_defs:
        conn.execute(
            "INSERT OR IGNORE INTO evaluators (key, label_zh, description, prompt, active) VALUES (?, ?, ?, ?, 1)",
            (key, label, desc, prompt),
        )
        if prompt:
            conn.execute(
                """
                UPDATE evaluators
                SET prompt=COALESCE(NULLIF(prompt, ''), ?)
                WHERE key=?
                """,
                (prompt, key),
            )
    metric_rows = conn.execute("SELECT id, key FROM ai_metrics WHERE active=1").fetchall()
    metric_map = {str(row[1]): int(row[0]) for row in metric_rows}
    for key, _label, _desc, _prompt in seed_defs:
        row = conn.execute("SELECT id FROM evaluators WHERE key=?", (key,)).fetchone()
        if not row:
            continue
        ev_id = int(row[0])
        if key in {"legou_minigame_evaluator", "rok_minigame_evaluator"}:
            allowed_keys = ["rok_cod_fit"]
            conn.execute("DELETE FROM evaluator_metrics WHERE evaluator_id=?", (ev_id,))
        elif key == "news_evaluator":
            allowed_keys = [k for k in metric_map.keys() if k != "rok_cod_fit"]
            has_any = conn.execute(
                "SELECT 1 FROM evaluator_metrics WHERE evaluator_id=? LIMIT 1",
                (ev_id,),
            ).fetchone()
            if has_any:
                continue
        else:
            allowed_keys = list(metric_map.keys())
        metric_ids = [metric_map[k] for k in allowed_keys if k in metric_map]
        if metric_ids:
            conn.executemany(
                "INSERT OR IGNORE INTO evaluator_metrics (evaluator_id, metric_id) VALUES (?, ?)",
                [(ev_id, mid) for mid in metric_ids],
            )
    conn.commit()


def seed_pipeline_classes(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("SELECT 1 FROM pipeline_classes LIMIT 1")
    except sqlite3.OperationalError:
        print("[WARN] pipeline_classes 表不存在，跳过管线类别插入")
        return
    conn.execute(
        "INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled) VALUES ('rok_minigame', 'ROK 副玩法新游', 'ROK 副玩法新游推荐', 1)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled) VALUES ('legou_minigame', '乐狗副玩法', 'YouTube 小游戏推荐', 1)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled) VALUES ('general_news', '综合资讯', '通用资讯管线', 1)"
    )
    rows = {str(row[1]): int(row[0]) for row in conn.execute("SELECT id, key FROM pipeline_classes").fetchall()}
    for key, cls_id in rows.items():
        if key == "general_news":
            for cat in ("game", "tech", "general", "humanities"):
                conn.execute(
                    "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                    (cls_id, cat),
                )
            for ev in ("news_evaluator",):
                conn.execute(
                    "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                    (cls_id, ev),
                )
            for wt in ("email_news", "feishu_news", "feishu_md", "info_html"):
                conn.execute(
                    "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                    (cls_id, wt),
                )
        elif key == "legou_minigame":
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                (cls_id, "game_yt"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                (cls_id, "legou_minigame_evaluator"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                (cls_id, "feishu_legou_game"),
            )
        elif key == "rok_minigame":
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                (cls_id, "game_yt"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                (cls_id, "rok_minigame_evaluator"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                (cls_id, "feishu_legou_game"),
            )
    conn.commit()


def seed_pipeline_template(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("SELECT 1 FROM pipelines LIMIT 1")
    except sqlite3.OperationalError:
        print("[WARN] pipelines 表不存在，跳过示例管线创建")
        return
    row = conn.execute("SELECT id FROM pipeline_classes WHERE key='rok_minigame'").fetchone()
    if not row:
        print("[WARN] 未找到 pipeline_classes.rok_minigame，跳过示例管线插入")
        return
    class_id = int(row[0])
    conn.execute(
        """
        INSERT OR IGNORE INTO pipelines (name, enabled, description, pipeline_class_id, evaluator_key, debug_enabled)
        VALUES ('rok-minigame-daily', 0, 'ROK 副玩法新游推荐', ?, 'rok_minigame_evaluator', 1)
        """,
        (class_id,),
    )
    pid_row = conn.execute(
        "SELECT id FROM pipelines WHERE name='rok-minigame-daily' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not pid_row:
        return
    pid = int(pid_row[0])
    conn.execute(
        """
        INSERT OR REPLACE INTO pipeline_filters (pipeline_id, all_categories, categories_json, include_src_json)
        VALUES (?, 0, ?, '[]')
        """,
        (pid, json.dumps(["game_yt"], ensure_ascii=False)),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO pipeline_writers (pipeline_id, type, hours, weights_json, bonus_json, limit_per_category, per_source_cap)
        VALUES (?, 'feishu_legou_game', 48, ?, NULL, ?, 3)
        """,
        (pid, json.dumps({"rok_cod_fit": 1}, ensure_ascii=False), json.dumps({"default": 5}, ensure_ascii=False)),
    )
    metric_id = None
    try:
        metric_row = conn.execute("SELECT id FROM ai_metrics WHERE key='rok_cod_fit'").fetchone()
        if metric_row:
            metric_id = int(metric_row[0])
    except sqlite3.OperationalError:
        metric_id = None
    if metric_id is not None:
        conn.execute(
            """
            INSERT OR REPLACE INTO pipeline_writer_metric_weights (pipeline_id, metric_id, weight, enabled)
            VALUES (?, ?, 1, 1)
            """,
            (pid, metric_id),
        )
    conn.commit()
    print(f"[INFO] 示例管线已存在/创建完成: rok-minigame-daily (id={pid}, enabled=0, debug=1)")


def main() -> None:
    parser = argparse.ArgumentParser(description="升级 AI 评分表为多评估器并新增 ROK 副玩法管线配置")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径 (默认: data/info.db)")
    parser.add_argument("--skip-template", action="store_true", help="跳过示例管线 rok-minigame-daily 的创建")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"数据库不存在: {db_path}")

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        ensure_ai_tables(conn)
        seed_pipeline_classes(conn)
        if not args.skip_template:
            seed_pipeline_template(conn)
    print("迁移完成：AI 评分表已支持多评估器，新增 rok_minigame 管线类别与评估器。")


if __name__ == "__main__":
    main()
