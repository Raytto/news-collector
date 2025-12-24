from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "info.db"

DATE_PLACEHOLDER_VARIANTS = ("${date_zh}", "$(date_zh)", "${data_zh}", "$(data_zh)")
DEFAULT_DATE_PLACEHOLDER = "${date_zh}"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS categories (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  key        TEXT NOT NULL UNIQUE,
  label_zh   TEXT NOT NULL,
  enabled    INTEGER NOT NULL DEFAULT 1,
  allow_parallel INTEGER NOT NULL DEFAULT 1,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sources (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  key          TEXT NOT NULL UNIQUE,
  label_zh     TEXT NOT NULL,
  enabled      INTEGER NOT NULL DEFAULT 1,
  category_key TEXT NOT NULL,
  script_path  TEXT NOT NULL,
  created_at   TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at   TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (category_key) REFERENCES categories(key)
);

CREATE INDEX IF NOT EXISTS idx_sources_enabled
  ON sources (enabled);

CREATE INDEX IF NOT EXISTS idx_sources_category
  ON sources (category_key, enabled);

CREATE TABLE IF NOT EXISTS source_address (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id  INTEGER NOT NULL,
  address    TEXT NOT NULL,
  FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_source_address_source
  ON source_address (source_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_source_address_unique
  ON source_address (source_id, address);

-- 管线类别
CREATE TABLE IF NOT EXISTS pipeline_classes (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  key          TEXT NOT NULL UNIQUE,
  label_zh     TEXT NOT NULL,
  description  TEXT,
  enabled      INTEGER NOT NULL DEFAULT 1,
  created_at   TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at   TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_class_categories (
  pipeline_class_id INTEGER NOT NULL,
  category_key      TEXT NOT NULL,
  PRIMARY KEY (pipeline_class_id, category_key),
  FOREIGN KEY (pipeline_class_id) REFERENCES pipeline_classes(id),
  FOREIGN KEY (category_key) REFERENCES categories(key)
);

CREATE TABLE IF NOT EXISTS pipeline_class_evaluators (
  pipeline_class_id INTEGER NOT NULL,
  evaluator_key     TEXT NOT NULL,
  PRIMARY KEY (pipeline_class_id, evaluator_key),
  FOREIGN KEY (pipeline_class_id) REFERENCES pipeline_classes(id)
);

CREATE TABLE IF NOT EXISTS pipeline_class_writers (
  pipeline_class_id INTEGER NOT NULL,
  writer_type       TEXT NOT NULL,
  PRIMARY KEY (pipeline_class_id, writer_type),
  FOREIGN KEY (pipeline_class_id) REFERENCES pipeline_classes(id)
);

-- 评估器定义
CREATE TABLE IF NOT EXISTS evaluators (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  key          TEXT NOT NULL UNIQUE,
  label_zh     TEXT NOT NULL,
  description  TEXT,
  prompt       TEXT,
  active       INTEGER NOT NULL DEFAULT 1,
  created_at   TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at   TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS evaluator_metrics (
  evaluator_id INTEGER NOT NULL,
  metric_id    INTEGER NOT NULL,
  PRIMARY KEY (evaluator_id, metric_id),
  FOREIGN KEY (evaluator_id) REFERENCES evaluators(id) ON DELETE CASCADE,
  FOREIGN KEY (metric_id) REFERENCES ai_metrics(id)
);

CREATE INDEX IF NOT EXISTS idx_evaluator_metrics_eval
  ON evaluator_metrics (evaluator_id);

CREATE TABLE IF NOT EXISTS pipelines (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  name          TEXT NOT NULL,
  enabled       INTEGER NOT NULL DEFAULT 1,
  -- 允许运行的星期（ISO 1-7）；NULL 表示不限制
  weekdays_json TEXT,
  description   TEXT,
  created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
  owner_user_id INTEGER,
  debug_enabled INTEGER NOT NULL DEFAULT 0,
  pipeline_class_id INTEGER,
  evaluator_key TEXT
);

CREATE TABLE IF NOT EXISTS pipeline_filters (
  pipeline_id      INTEGER NOT NULL,
  all_categories   INTEGER NOT NULL DEFAULT 1,
  categories_json  TEXT,
  all_src          INTEGER NOT NULL DEFAULT 1,
  include_src_json TEXT,
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id)
);

CREATE TABLE IF NOT EXISTS pipeline_writers (
  pipeline_id         INTEGER NOT NULL,
  type                TEXT NOT NULL,
  hours               INTEGER NOT NULL,
  weights_json        TEXT,
  bonus_json          TEXT,
  limit_per_category  TEXT,
  per_source_cap      INTEGER,
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id)
);

CREATE TABLE IF NOT EXISTS pipeline_writer_metric_weights (
  pipeline_id INTEGER NOT NULL,
  metric_id   INTEGER NOT NULL,
  weight      REAL    NOT NULL,
  enabled     INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at  TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (pipeline_id, metric_id),
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id),
  FOREIGN KEY (metric_id) REFERENCES ai_metrics(id)
);

CREATE INDEX IF NOT EXISTS idx_wm_weights_pipeline
  ON pipeline_writer_metric_weights (pipeline_id);

CREATE TABLE IF NOT EXISTS source_runs (
  source_id   INTEGER PRIMARY KEY,
  last_run_at TEXT NOT NULL,
  FOREIGN KEY (source_id) REFERENCES sources(id)
);

CREATE TABLE IF NOT EXISTS pipeline_deliveries_email (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  pipeline_id  INTEGER NOT NULL,
  email        TEXT NOT NULL,
  subject_tpl  TEXT NOT NULL,
  deliver_type TEXT NOT NULL DEFAULT 'email',
  UNIQUE(pipeline_id),
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id)
);

CREATE TABLE IF NOT EXISTS pipeline_deliveries_feishu (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  pipeline_id  INTEGER NOT NULL,
  app_id       TEXT NOT NULL,
  app_secret   TEXT NOT NULL,
  to_all_chat  INTEGER NOT NULL DEFAULT 0,
  chat_id      TEXT,
  title_tpl    TEXT,
  to_all       INTEGER DEFAULT 0,
  content_json TEXT,
  deliver_type TEXT NOT NULL DEFAULT 'feishu',
  UNIQUE(pipeline_id),
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  pipeline_id  INTEGER NOT NULL,
  started_at   TEXT DEFAULT CURRENT_TIMESTAMP,
  finished_at  TEXT,
  status       TEXT,
  summary      TEXT,
  FOREIGN KEY (pipeline_id) REFERENCES pipelines(id)
);

-- Users and Auth
CREATE TABLE IF NOT EXISTS users (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  email          TEXT NOT NULL UNIQUE,
  name           TEXT NOT NULL,
  is_admin       INTEGER NOT NULL DEFAULT 0,
  enabled        INTEGER NOT NULL DEFAULT 1,
  avatar_url     TEXT,
  created_at     TEXT DEFAULT CURRENT_TIMESTAMP,
  verified_at    TEXT,
  last_login_at  TEXT,
  manual_push_count    INTEGER NOT NULL DEFAULT 0,
  manual_push_date     TEXT,
  manual_push_last_at  TEXT
);

CREATE TABLE IF NOT EXISTS user_sessions (
  id            TEXT PRIMARY KEY,
  user_id       INTEGER NOT NULL,
  token_hash    TEXT NOT NULL,
  created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
  last_seen_at  TEXT,
  expires_at    TEXT NOT NULL,
  revoked_at    TEXT,
  ip            TEXT,
  user_agent    TEXT,
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_user_sessions_token_hash
  ON user_sessions (token_hash);

CREATE INDEX IF NOT EXISTS idx_user_sessions_user
  ON user_sessions (user_id, expires_at);

CREATE TABLE IF NOT EXISTS auth_email_codes (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  email         TEXT NOT NULL,
  user_id       INTEGER,
  purpose       TEXT NOT NULL,
  code_hash     TEXT NOT NULL,
  expires_at    TEXT NOT NULL,
  consumed_at   TEXT,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  max_attempts  INTEGER NOT NULL DEFAULT 5,
  resent_count  INTEGER NOT NULL DEFAULT 0,
  created_ip    TEXT,
  user_agent    TEXT,
  created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_auth_codes_active_unique
ON auth_email_codes (email, purpose)
WHERE consumed_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_auth_codes_lookup
  ON auth_email_codes (email, purpose, expires_at);

-- 资源可见性与白名单
CREATE TABLE IF NOT EXISTS resource_visibility_rules (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  resource_type   TEXT NOT NULL,   -- 'pipeline_class' | 'evaluator' | 'writer_type'
  resource_key    TEXT NOT NULL,
  visibility      TEXT NOT NULL DEFAULT 'public', -- 'public' | 'restricted'
  memo            TEXT,
  created_by      INTEGER,
  updated_by      INTEGER,
  created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at      TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(resource_type, resource_key)
);

CREATE TABLE IF NOT EXISTS resource_visibility_users (
  rule_id     INTEGER NOT NULL,
  user_id     INTEGER NOT NULL,
  created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (rule_id, user_id),
  FOREIGN KEY (rule_id) REFERENCES resource_visibility_rules(id),
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_rvr_resource ON resource_visibility_rules (resource_type, resource_key);
CREATE INDEX IF NOT EXISTS idx_rvr_visibility ON resource_visibility_rules (visibility);
CREATE INDEX IF NOT EXISTS idx_rvu_user ON resource_visibility_users (user_id);
"""

# Defaults aligned with writers (email_writer.py / feishu_writer.py)
DEFAULT_METRICS: Tuple[Dict[str, object], ...] = (
    {
        "key": "rok_cod_fit",
        "label_zh": "ROK/COD 副玩法结合可能性",
        "default_weight": 1.0,
        "sort_order": 10,
    },
    {"key": "timeliness", "label_zh": "时效性", "default_weight": 0.14, "sort_order": 10},
    {"key": "game_relevance", "label_zh": "游戏相关性", "default_weight": 0.20, "sort_order": 20},
    {"key": "mobile_game_relevance", "label_zh": "手游相关性", "default_weight": 0.09, "sort_order": 30},
    {"key": "ai_relevance", "label_zh": "AI相关性", "default_weight": 0.14, "sort_order": 40},
    {"key": "tech_relevance", "label_zh": "科技相关性", "default_weight": 0.11, "sort_order": 50},
    {"key": "quality", "label_zh": "文章质量", "default_weight": 0.13, "sort_order": 60},
    {"key": "insight", "label_zh": "洞察力", "default_weight": 0.08, "sort_order": 70},
    {"key": "depth", "label_zh": "深度", "default_weight": 0.06, "sort_order": 80},
    {"key": "novelty", "label_zh": "新颖度", "default_weight": 0.05, "sort_order": 90},
)

DEFAULT_WEIGHTS: Dict[str, float] = {
    str(metric["key"]): float(metric.get("default_weight") or 0.0) for metric in DEFAULT_METRICS
}

DEFAULT_SOURCE_BONUS: Dict[str, float] = {
    "openai.research": 3.0,
    "deepmind": 1.0,
    "qbitai-zhiku": 2.0,
}

DEFAULT_EVALUATOR_KEY = "news_evaluator"
DEFAULT_WRITER_TYPES: tuple[str, ...] = (
    "email_news",
    "feishu_news",
    "feishu_legou_game",
    "feishu_md",
    "info_html",
)

RESTRICTED_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("pipeline_class", "legou_minigame"),
    ("pipeline_class", "rok_minigame"),
    ("evaluator", "legou_minigame_evaluator"),
    ("evaluator", "rok_minigame_evaluator"),
    ("writer_type", "feishu_legou_game"),
)

_MISSING = object()
DEFAULT_INFO_SEARCH_FIELDS: tuple[str, ...] = ("title", "link")
INFO_SEARCH_FIELD_MAP: dict[str, str] = {
    "title": "i.title",
    "link": "i.link",
    "detail": "i.detail",
    "ai_summary": "r.ai_summary",
    "ai_summary_long": "r.ai_summary_long",
    "ai_comment": "r.ai_comment",
    "ai_key_concepts": "r.ai_key_concepts",
}


def _get_env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _table_columns(conn: sqlite3.Connection, table: str) -> list[tuple]:
    try:
        return conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.OperationalError:
        return []


def _pk_columns(rows: list[tuple]) -> list[str]:
    return [str(row[1]) for row in rows if len(row) >= 6 and int(row[5] or 0) > 0]


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(str(row[1]) == column for row in _table_columns(conn, table))


def _ensure_score_indexes(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_info_ai_scores_info_eval
        ON info_ai_scores (info_id, evaluator_key)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_info_ai_scores_eval_metric
        ON info_ai_scores (evaluator_key, metric_id)
        """
    )


def _ensure_review_indexes(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_info_ai_review_info_eval ON info_ai_review (info_id, evaluator_key)"
    )


def _ensure_visibility_tables(conn: sqlite3.Connection) -> None:
    """Create visibility tables when missing (idempotent for existing deployments)."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS resource_visibility_rules (
          id              INTEGER PRIMARY KEY AUTOINCREMENT,
          resource_type   TEXT NOT NULL,
          resource_key    TEXT NOT NULL,
          visibility      TEXT NOT NULL DEFAULT 'public',
          memo            TEXT,
          created_by      INTEGER,
          updated_by      INTEGER,
          created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
          updated_at      TEXT DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(resource_type, resource_key)
        );

        CREATE TABLE IF NOT EXISTS resource_visibility_users (
          rule_id     INTEGER NOT NULL,
          user_id     INTEGER NOT NULL,
          created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY (rule_id, user_id),
          FOREIGN KEY (rule_id) REFERENCES resource_visibility_rules(id),
          FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE INDEX IF NOT EXISTS idx_rvr_resource ON resource_visibility_rules (resource_type, resource_key);
        CREATE INDEX IF NOT EXISTS idx_rvr_visibility ON resource_visibility_rules (visibility);
        CREATE INDEX IF NOT EXISTS idx_rvu_user ON resource_visibility_users (user_id);
        """
    )
    conn.commit()


def _known_writer_types(conn: sqlite3.Connection) -> list[str]:
    """Return a deduped list of writer types observed in pipeline_class_writers/pipeline_writers or defaults."""
    values: set[str] = set(DEFAULT_WRITER_TYPES)
    try:
        rows = conn.execute("SELECT DISTINCT writer_type FROM pipeline_class_writers").fetchall()
        for row in rows:
            val = str(row[0] or "").strip()
            if val:
                values.add(val)
    except Exception:
        pass
    try:
        rows = conn.execute("SELECT DISTINCT type FROM pipeline_writers").fetchall()
        for row in rows:
            val = str(row[0] or "").strip()
            if val:
                values.add(val)
    except Exception:
        pass
    return sorted(values)


def _normalize_visibility_value(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    if text in {"restricted", "private", "limit", "limited"}:
        return "restricted"
    return "public"


def _normalize_user_ids(raw: Any) -> list[int]:
    if raw is None:
        return []
    result: list[int] = []
    seen: set[int] = set()
    items: Iterable[Any]
    if isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = [raw]
    for item in items:
        try:
            uid = int(item)
        except (TypeError, ValueError):
            continue
        if uid < 0 or uid in seen:
            continue
        seen.add(uid)
        result.append(uid)
    return result


def _load_visibility_maps(conn: sqlite3.Connection) -> tuple[dict[tuple[str, str], dict], dict[int, set[int]], dict[int, list[dict]]]:
    """Load rules + whitelist for quick lookups.

    Returns:
        rules: {(resource_type, resource_key) -> {id, visibility, memo, created_by, updated_by, created_at, updated_at}}
        whitelist_map: {rule_id -> set(user_id)}
        whitelist_detail: {rule_id -> [{id, email, name}]}
    """
    rule_rows = conn.execute(
        """
        SELECT id, resource_type, resource_key, visibility, memo, created_by, updated_by, created_at, updated_at
        FROM resource_visibility_rules
        """
    ).fetchall()
    rules: dict[tuple[str, str], dict] = {}
    for row in rule_rows:
        rtype = str(row["resource_type"] or "").strip()
        rkey = str(row["resource_key"] or "").strip()
        if not rtype or not rkey:
            continue
        rules[(rtype, rkey)] = {
            "id": int(row["id"]),
            "visibility": _normalize_visibility_value(row["visibility"]),
            "memo": row["memo"],
            "created_by": row["created_by"],
            "updated_by": row["updated_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
    whitelist_map: dict[int, set[int]] = {}
    whitelist_detail: dict[int, list[dict]] = {}
    wl_rows = conn.execute(
        """
        SELECT uvr.rule_id, uvr.user_id, u.email, u.name
        FROM resource_visibility_users AS uvr
        LEFT JOIN users AS u ON u.id = uvr.user_id
        """
    ).fetchall()
    for row in wl_rows:
        rid = int(row["rule_id"])
        uid = int(row["user_id"])
        whitelist_map.setdefault(rid, set()).add(uid)
        whitelist_detail.setdefault(rid, []).append(
            {
                "id": uid,
                "email": row["email"],
                "name": row["name"],
            }
        )
    return rules, whitelist_map, whitelist_detail


def _visibility_reason_for_user(
    rule: Optional[dict],
    user_id: Optional[int],
    is_admin: bool,
    whitelist_map: dict[int, set[int]],
) -> Optional[str]:
    if is_admin:
        return "admin"
    if not rule:
        return "public"
    visibility = _normalize_visibility_value(rule.get("visibility"))
    if visibility != "restricted":
        return "public"
    if user_id is None:
        return None
    rid = int(rule["id"])
    if user_id in whitelist_map.get(rid, set()):
        return "whitelist"
    return None


def _ensure_visibility_rule(
    conn: sqlite3.Connection,
    resource_type: str,
    resource_key: str,
    *,
    visibility: str = "public",
    whitelist_user_ids: Optional[Iterable[int]] = None,
    memo: Optional[str] = None,
    actor_user_id: Optional[int] = None,
) -> int:
    """Create rule if missing; update visibility/whitelist when provided."""
    _ensure_visibility_tables(conn)
    rtype = str(resource_type or "").strip()
    rkey = str(resource_key or "").strip()
    if not rtype or not rkey:
        raise ValueError("resource_type/resource_key 不能为空")
    visibility_val = _normalize_visibility_value(visibility)
    cur = conn.cursor()
    existing = cur.execute(
        "SELECT id FROM resource_visibility_rules WHERE resource_type=? AND resource_key=?",
        (rtype, rkey),
    ).fetchone()
    if existing:
        rid = int(existing[0])
        cur.execute(
            """
            UPDATE resource_visibility_rules
            SET visibility=?, memo=COALESCE(?, memo), updated_by=COALESCE(?, updated_by), updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (visibility_val, memo, actor_user_id, rid),
        )
    else:
        cur.execute(
            """
            INSERT OR IGNORE INTO resource_visibility_rules (resource_type, resource_key, visibility, memo, created_by, updated_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (rtype, rkey, visibility_val, memo, actor_user_id, actor_user_id),
        )
        rid_row = cur.execute(
            "SELECT id FROM resource_visibility_rules WHERE resource_type=? AND resource_key=?",
            (rtype, rkey),
        ).fetchone()
        if not rid_row:
            conn.commit()
            raise ValueError("创建可见性规则失败")
        rid = int(rid_row[0])
    if whitelist_user_ids is not None:
        ids = _normalize_user_ids(whitelist_user_ids)
        cur.execute("DELETE FROM resource_visibility_users WHERE rule_id=?", (rid,))
        if ids:
            cur.executemany(
                "INSERT OR IGNORE INTO resource_visibility_users (rule_id, user_id) VALUES (?, ?)",
                [(rid, uid) for uid in ids],
            )
    conn.commit()
    return rid


def set_visibility_rule(
    conn: sqlite3.Connection,
    resource_type: str,
    resource_key: str,
    *,
    visibility: Any = _MISSING,
    whitelist_user_ids: Any = _MISSING,
    memo: Any = _MISSING,
    actor_user_id: Optional[int] = None,
) -> int:
    """Upsert a visibility rule; supports partial updates (keep whitelist when not provided)."""
    rtype = str(resource_type or "").strip()
    rkey = str(resource_key or "").strip()
    if not rtype or not rkey:
        raise ValueError("resource_type/resource_key 不能为空")
    cur = conn.cursor()
    existing = cur.execute(
        "SELECT id, visibility, memo FROM resource_visibility_rules WHERE resource_type=? AND resource_key=?",
        (rtype, rkey),
    ).fetchone()
    current_vis = _normalize_visibility_value(existing["visibility"]) if existing else "public"
    current_memo = existing["memo"] if existing else None
    new_vis = current_vis if visibility is _MISSING else _normalize_visibility_value(visibility)
    new_memo = current_memo if memo is _MISSING else memo
    wl_ids: Optional[list[int]]
    if whitelist_user_ids is _MISSING:
        wl_ids = None  # keep
    else:
        wl_ids = _normalize_user_ids(whitelist_user_ids)
    rid = _ensure_visibility_rule(
        conn,
        rtype,
        rkey,
        visibility=new_vis,
        whitelist_user_ids=wl_ids,
        memo=new_memo,
        actor_user_id=actor_user_id,
    )
    return rid


def delete_visibility_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    """Delete a rule only when it is public and has no whitelist."""
    cur = conn.cursor()
    row = cur.execute(
        "SELECT id, visibility FROM resource_visibility_rules WHERE id=?",
        (rule_id,),
    ).fetchone()
    if not row:
        raise ValueError("规则不存在")
    visibility = _normalize_visibility_value(row["visibility"])
    wl = cur.execute(
        "SELECT COUNT(1) FROM resource_visibility_users WHERE rule_id=?",
        (rule_id,),
    ).fetchone()[0]
    if visibility != "public" or int(wl or 0) > 0:
        raise ValueError("仅允许删除公开且无白名单的规则")
    cur.execute("DELETE FROM resource_visibility_rules WHERE id=?", (rule_id,))
    conn.commit()


def list_visibility_rules(
    conn: sqlite3.Connection,
    resource_type: Optional[str] = None,
    keyword: Optional[str] = None,
) -> list[dict]:
    """List rules with whitelist detail (admin-only usage)."""
    rules, whitelist_map, whitelist_detail = _load_visibility_maps(conn)
    result: list[dict] = []
    keyword_lower = (keyword or "").strip().lower()
    for (rtype, rkey), info in rules.items():
        if resource_type and rtype != resource_type:
            continue
        if keyword_lower and keyword_lower not in rkey.lower():
            continue
        wl_ids = sorted(whitelist_map.get(info["id"], set()))
        result.append(
            {
                "id": info["id"],
                "resource_type": rtype,
                "resource_key": rkey,
                "visibility": info.get("visibility") or "public",
                "memo": info.get("memo"),
                "created_by": info.get("created_by"),
                "updated_by": info.get("updated_by"),
                "created_at": info.get("created_at"),
                "updated_at": info.get("updated_at"),
                "whitelist_user_ids": wl_ids,
                "whitelist_users": whitelist_detail.get(info["id"], []),
                "whitelist_count": len(wl_ids),
            }
        )
    result.sort(key=lambda x: (x["resource_type"], x["resource_key"]))
    return result


def get_visibility_rule_by_id(conn: sqlite3.Connection, rule_id: int) -> Optional[dict]:
    rules, whitelist_map, whitelist_detail = _load_visibility_maps(conn)
    for (rtype, rkey), info in rules.items():
        if int(info["id"]) != int(rule_id):
            continue
        wl_ids = sorted(whitelist_map.get(info["id"], set()))
        return {
            "id": info["id"],
            "resource_type": rtype,
            "resource_key": rkey,
            "visibility": info.get("visibility") or "public",
            "memo": info.get("memo"),
            "created_by": info.get("created_by"),
            "updated_by": info.get("updated_by"),
            "created_at": info.get("created_at"),
            "updated_at": info.get("updated_at"),
            "whitelist_user_ids": wl_ids,
            "whitelist_users": whitelist_detail.get(info["id"], []),
            "whitelist_count": len(wl_ids),
        }
    return None


def ensure_visibility_defaults(conn: sqlite3.Connection) -> None:
    """Ensure every existing resource has a visibility rule (default public)."""
    _ensure_visibility_tables(conn)
    # Gather resources
    try:
        class_rows = conn.execute("SELECT key FROM pipeline_classes").fetchall()
    except sqlite3.OperationalError:
        class_rows = []
    try:
        evaluator_rows = conn.execute("SELECT key FROM evaluators").fetchall()
    except sqlite3.OperationalError:
        evaluator_rows = []
    writer_types = _known_writer_types(conn)
    rules_set = {(rtype, rkey) for rtype, rkey in RESTRICTED_DEFAULTS}
    for row in class_rows:
        key = str(row[0] or "").strip()
        if not key:
            continue
        default_vis = "restricted" if ("pipeline_class", key) in rules_set else "public"
        _ensure_visibility_rule(conn, "pipeline_class", key, visibility=default_vis)
    for row in evaluator_rows:
        key = str(row[0] or "").strip()
        if not key:
            continue
        default_vis = "restricted" if ("evaluator", key) in rules_set else "public"
        _ensure_visibility_rule(conn, "evaluator", key, visibility=default_vis)
    for wt in writer_types:
        default_vis = "restricted" if ("writer_type", wt) in rules_set else "public"
        _ensure_visibility_rule(conn, "writer_type", wt, visibility=default_vis)
    conn.commit()


def list_visible_resources_for_user(conn: sqlite3.Connection, user: Optional[dict]) -> dict:
    """Return visible resource keys grouped by type and reason."""
    rules, whitelist_map, _ = _load_visibility_maps(conn)
    uid: Optional[int]
    try:
        uid = int(user.get("id")) if user and user.get("id") is not None else None
    except Exception:
        uid = None
    try:
        is_admin = int(user.get("is_admin", 0)) == 1 if user else False
    except Exception:
        is_admin = False

    def _build(resource_type: str, keys: Iterable[str]) -> list[dict]:
        items: list[dict] = []
        seen: set[str] = set()
        for key in keys:
            norm_key = str(key or "").strip()
            if not norm_key or norm_key in seen:
                continue
            seen.add(norm_key)
            rule = rules.get((resource_type, norm_key))
            reason = _visibility_reason_for_user(rule, uid, is_admin, whitelist_map)
            if reason:
                items.append({"key": norm_key, "reason": reason})
        return items

    try:
        class_keys = [row[0] for row in conn.execute("SELECT key FROM pipeline_classes").fetchall()]
    except sqlite3.OperationalError:
        class_keys = []
    try:
        evaluator_keys = [row[0] for row in conn.execute("SELECT key FROM evaluators").fetchall()]
    except sqlite3.OperationalError:
        evaluator_keys = []
    writer_keys = _known_writer_types(conn)

    return {
        "pipeline_class": _build("pipeline_class", class_keys),
        "evaluator": _build("evaluator", evaluator_keys),
        "writer_type": _build("writer_type", writer_keys),
    }


def can_access_resource(
    conn: sqlite3.Connection,
    resource_type: str,
    resource_key: str,
    user: Optional[dict],
    *,
    preloaded: Optional[tuple[dict, dict, dict]] = None,
) -> tuple[bool, Optional[str]]:
    """Check visibility-based access for a resource."""
    rules, wl_map, _ = preloaded if preloaded else _load_visibility_maps(conn)
    uid: Optional[int]
    try:
        uid = int(user.get("id")) if user and user.get("id") is not None else None
    except Exception:
        uid = None
    try:
        is_admin = int(user.get("is_admin", 0)) == 1 if user else False
    except Exception:
        is_admin = False
    reason = _visibility_reason_for_user(rules.get((resource_type, resource_key)), uid, is_admin, wl_map)
    return (reason is not None, reason)

def migrate_info_ai_review(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "info_ai_review")
    if cols:
        pk_cols = set(_pk_columns(cols))
        has_eval = any(str(row[1]) == "evaluator_key" for row in cols)
        if has_eval and pk_cols == {"info_id", "evaluator_key"}:
            _ensure_review_indexes(conn)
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
    _ensure_review_indexes(conn)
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
            _ensure_score_indexes(conn)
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
    _ensure_score_indexes(conn)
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
    # Seed metrics
    existing_keys = {row[0] for row in conn.execute("SELECT key FROM ai_metrics")}
    to_insert = [
        (
            metric["key"],
            metric["label_zh"],
            metric.get("rate_guide_zh"),
            metric.get("default_weight"),
            metric.get("sort_order"),
        )
        for metric in DEFAULT_METRICS
        if metric["key"] not in existing_keys
    ]
    if to_insert:
        conn.executemany(
            """
            INSERT INTO ai_metrics (key, label_zh, rate_guide_zh, default_weight, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            to_insert,
        )
    # Seed evaluators
    seed_defs = (
        ("news_evaluator", "资讯评估器", "通用资讯评估", ""),
        ("legou_minigame_evaluator", "乐狗副玩法评估器", "乐狗 YouTube 副玩法评估", ""),
        ("rok_minigame_evaluator", "ROK 副玩法评估器", "ROK 副玩法新游评估", ""),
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
    try:
        metric_rows = conn.execute("SELECT id, key FROM ai_metrics WHERE active=1").fetchall()
        metric_id_map = {str(row[1]): int(row[0]) for row in metric_rows}
        for key, _label, _desc, _prompt in seed_defs:
            row = conn.execute("SELECT id FROM evaluators WHERE key=?", (key,)).fetchone()
            if not row:
                continue
            ev_id = int(row[0])
            if key in {"legou_minigame_evaluator", "rok_minigame_evaluator"}:
                allowed_keys = ["rok_cod_fit"]
                conn.execute("DELETE FROM evaluator_metrics WHERE evaluator_id=?", (ev_id,))
            elif key == "news_evaluator":
                allowed_keys = [k for k in metric_id_map.keys() if k != "rok_cod_fit"]
                has_any = conn.execute(
                    "SELECT 1 FROM evaluator_metrics WHERE evaluator_id=? LIMIT 1",
                    (ev_id,),
                ).fetchone()
                if has_any:
                    continue
            else:
                has_any = conn.execute(
                    "SELECT 1 FROM evaluator_metrics WHERE evaluator_id=? LIMIT 1",
                    (ev_id,),
                ).fetchone()
                if has_any:
                    continue
                allowed_keys = list(metric_id_map.keys())
            metric_ids = [metric_id_map[k] for k in allowed_keys if k in metric_id_map]
            if metric_ids:
                conn.executemany(
                    "INSERT OR IGNORE INTO evaluator_metrics (evaluator_id, metric_id) VALUES (?, ?)",
                    [(ev_id, mid) for mid in metric_ids],
                )
    except Exception:
        pass
    conn.commit()

def ensure_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(DB_PATH)) as conn:
        conn.executescript(SCHEMA_SQL)
        ensure_ai_tables(conn)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(pipeline_writers)")
        existing_cols = {row[1] for row in cur.fetchall()}
        if "limit_per_category" not in existing_cols:
            cur.execute("ALTER TABLE pipeline_writers ADD COLUMN limit_per_category TEXT")
        if "per_source_cap" not in existing_cols:
            cur.execute("ALTER TABLE pipeline_writers ADD COLUMN per_source_cap INTEGER")
        # Add allow_parallel to categories when missing
        cur.execute("PRAGMA table_info(categories)")
        cat_cols = {row[1] for row in cur.fetchall()}
        if "allow_parallel" not in cat_cols:
            cur.execute("ALTER TABLE categories ADD COLUMN allow_parallel INTEGER NOT NULL DEFAULT 1")
        # Add owner_user_id to pipelines if missing
        cur.execute("PRAGMA table_info(pipelines)")
        p_cols = {row[1] for row in cur.fetchall()}
        if "owner_user_id" not in p_cols:
            cur.execute("ALTER TABLE pipelines ADD COLUMN owner_user_id INTEGER")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_pipelines_owner ON pipelines (owner_user_id)")
        # Add debug_enabled column to pipelines if missing (default OFF)
        cur.execute("PRAGMA table_info(pipelines)")
        p_cols = {row[1] for row in cur.fetchall()}
        if "debug_enabled" not in p_cols:
            cur.execute("ALTER TABLE pipelines ADD COLUMN debug_enabled INTEGER NOT NULL DEFAULT 0")
        # Add weekdays_json column to pipelines if missing (weekday gating)
        cur.execute("PRAGMA table_info(pipelines)")
        p_cols = {row[1] for row in cur.fetchall()}
        if "weekdays_json" not in p_cols:
            cur.execute("ALTER TABLE pipelines ADD COLUMN weekdays_json TEXT")
        # Add pipeline_class_id/evaluator_key columns to pipelines if missing
        cur.execute("PRAGMA table_info(pipelines)")
        p_cols = {row[1] for row in cur.fetchall()}
        if "pipeline_class_id" not in p_cols:
            cur.execute("ALTER TABLE pipelines ADD COLUMN pipeline_class_id INTEGER")
        if "evaluator_key" not in p_cols:
            cur.execute("ALTER TABLE pipelines ADD COLUMN evaluator_key TEXT")
        # Add store_link to info when table already exists
        try:
            cur.execute("PRAGMA table_info(info)")
            info_cols = {row[1] for row in cur.fetchall()}
            if info_cols and "store_link" not in info_cols:
                cur.execute("ALTER TABLE info ADD COLUMN store_link TEXT")
            if info_cols and "creator" not in info_cols:
                cur.execute("ALTER TABLE info ADD COLUMN creator TEXT")
        except sqlite3.OperationalError:
            pass
        # Backfill defaults when new columns were added
        try:
            row_general = cur.execute(
                "SELECT id FROM pipeline_classes WHERE key='general_news' ORDER BY id LIMIT 1"
            ).fetchone()
            default_class_id = int(row_general[0]) if row_general else None
        except sqlite3.OperationalError:
            default_class_id = None
        if default_class_id is not None:
            cur.execute(
                "UPDATE pipelines SET pipeline_class_id=? WHERE pipeline_class_id IS NULL",
                (default_class_id,),
            )
        cur.execute("UPDATE pipelines SET evaluator_key='news_evaluator' WHERE evaluator_key IS NULL")
        # Add enabled column to users if missing
        cur.execute("PRAGMA table_info(users)")
        u_cols = {row[1] for row in cur.fetchall()}
        if "enabled" not in u_cols:
            cur.execute("ALTER TABLE users ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
        if "manual_push_count" not in u_cols:
            cur.execute("ALTER TABLE users ADD COLUMN manual_push_count INTEGER NOT NULL DEFAULT 0")
        if "manual_push_date" not in u_cols:
            cur.execute("ALTER TABLE users ADD COLUMN manual_push_date TEXT")
        if "manual_push_last_at" not in u_cols:
            cur.execute("ALTER TABLE users ADD COLUMN manual_push_last_at TEXT")
        # Migrate pipelines table to drop UNIQUE constraint on name if present
        row = cur.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='pipelines'"
        ).fetchone()
        table_sql = row[0] if row and row[0] else ""
        # If the original table was created with a UNIQUE constraint on name, rebuild table
        if "UNIQUE" in table_sql.upper():
            # Disable foreign key checks during migration
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                cur.execute("ALTER TABLE pipelines RENAME TO pipelines_old")
                # Recreate without UNIQUE constraint on name (keep NOT NULL to avoid None values)
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pipelines (
                      id            INTEGER PRIMARY KEY AUTOINCREMENT,
                      name          TEXT NOT NULL,
                      enabled       INTEGER NOT NULL DEFAULT 1,
                      weekdays_json TEXT,
                      description   TEXT,
                      created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
                      updated_at    TEXT DEFAULT CURRENT_TIMESTAMP,
                      owner_user_id INTEGER,
                      debug_enabled INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                # Copy data across
                cur.execute(
                    """
                    INSERT INTO pipelines (id, name, enabled, weekdays_json, description, created_at, updated_at, owner_user_id, debug_enabled)
                    SELECT id, name, enabled, NULL as weekdays_json, description, created_at, updated_at, owner_user_id, 0 as debug_enabled
                    FROM pipelines_old
                    """
                )
                # Drop old table
                cur.execute("DROP TABLE pipelines_old")
                # Recreate index for owner if missing
                cur.execute("CREATE INDEX IF NOT EXISTS idx_pipelines_owner ON pipelines (owner_user_id)")
            finally:
                conn.execute("PRAGMA foreign_keys = ON")
        # Seed默认管线类别
        try:
            cur.execute(
                """
                INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled)
                VALUES ('general_news', '综合资讯', '通用资讯管线', 1)
                """
            )
            cur.execute(
                """
                INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled)
                VALUES ('legou_minigame', '乐狗副玩法', 'YouTube 小游戏推荐', 1)
                """
            )
            cur.execute(
                """
                INSERT OR IGNORE INTO pipeline_classes (key, label_zh, description, enabled)
                VALUES ('rok_minigame', 'ROK 副玩法新游', 'ROK 副玩法新游推荐', 1)
                """
            )
        except sqlite3.OperationalError:
            # 表不存在时静默跳过
            pass
        else:
            try:
                row_general = cur.execute(
                    "SELECT id FROM pipeline_classes WHERE key='general_news' ORDER BY id LIMIT 1"
                ).fetchone()
                row_minigame = cur.execute(
                    "SELECT id FROM pipeline_classes WHERE key='legou_minigame' ORDER BY id LIMIT 1"
                ).fetchone()
                row_rok = cur.execute(
                    "SELECT id FROM pipeline_classes WHERE key='rok_minigame' ORDER BY id LIMIT 1"
                ).fetchone()
                if row_general:
                    general_id = int(row_general[0])
                    cur.execute(
                        "UPDATE pipelines SET pipeline_class_id=? WHERE pipeline_class_id IS NULL",
                        (general_id,),
                    )
                    # 默认综合资讯类允许平台已有的通用资讯类别
                    # 注：乐狗副玩法使用 game_yt，保持分组隔离
                    for cat in ("game", "tech", "general", "humanities"):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                                (general_id, cat),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for ev in ("news_evaluator",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                                (general_id, ev),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for wt in ("email_news", "feishu_news", "feishu_md", "info_html"):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                                (general_id, wt),
                            )
                        except sqlite3.IntegrityError:
                            pass
                if row_minigame:
                    minigame_id = int(row_minigame[0])
                    for cat in ("game_yt",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                                (minigame_id, cat),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for ev in ("legou_minigame_evaluator",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                                (minigame_id, ev),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for wt in ("feishu_legou_game",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                                (minigame_id, wt),
                            )
                        except sqlite3.IntegrityError:
                            pass
                if row_rok:
                    rok_id = int(row_rok[0])
                    for cat in ("game_yt",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                                (rok_id, cat),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for ev in ("rok_minigame_evaluator",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                                (rok_id, ev),
                            )
                        except sqlite3.IntegrityError:
                            pass
                    for wt in ("feishu_legou_game",):
                        try:
                            cur.execute(
                                "INSERT OR IGNORE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                                (rok_id, wt),
                            )
                        except sqlite3.IntegrityError:
                            pass
            except sqlite3.OperationalError:
                pass
        # Ensure visibility tables & defaults
        try:
            ensure_visibility_defaults(conn)
        except Exception as exc:
            print(f"[WARN] ensure_visibility_defaults failed: {exc}")
        conn.commit()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _normalize_limit_map(value: Any) -> Optional[Dict[str, int]]:
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, (int, float)):
        return {"default": int(value)}
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError:
            try:
                return {"default": int(s)}
            except (TypeError, ValueError):
                return None
        else:
            value = parsed
    if isinstance(value, dict):
        result: Dict[str, int] = {}
        for k, v in value.items():
            key = str(k).strip()
            if not key:
                continue
            try:
                result[key] = int(v)
            except (TypeError, ValueError):
                continue
        return result
    return None


def _limit_map_to_json(limit_map: Optional[Dict[str, int]]) -> Optional[str]:
    if limit_map is None:
        return None
    return json.dumps(limit_map, ensure_ascii=False)


def _normalize_email_subject_tpl(value: Any) -> str:
    raw = str(value or "")
    for placeholder in DATE_PLACEHOLDER_VARIANTS:
        raw = raw.replace(placeholder, "")
    stripped = raw.strip()
    if not stripped:
        return DEFAULT_DATE_PLACEHOLDER
    return f"{stripped}{DEFAULT_DATE_PLACEHOLDER}"


def _ensure_metric_key(conn: sqlite3.Connection, raw_key: Any) -> Optional[str]:
    key = str(raw_key or "").strip()
    if not key:
        return None
    row = conn.execute("SELECT key FROM ai_metrics WHERE key=?", (key,)).fetchone()
    if row:
        return str(row[0])
    if key.isdigit():
        row = conn.execute("SELECT key FROM ai_metrics WHERE id=?", (int(key),)).fetchone()
        if row:
            return str(row[0])
    return None


def _normalize_weights_json(conn: sqlite3.Connection, raw_value: Any) -> Optional[str]:
    if raw_value is None:
        return None
    value = raw_value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError:
            return s
        else:
            value = parsed
    if isinstance(value, dict):
        normalized: Dict[str, float] = {}
        for key, val in value.items():
            metric_key = _ensure_metric_key(conn, key)
            if metric_key is None:
                print(f"[WARN] normalize_weights_json: 跳过未知指标 {key!r}")
                continue
            try:
                normalized[metric_key] = float(val)
            except (TypeError, ValueError):
                continue
        return json.dumps(normalized, ensure_ascii=False)
    return str(value)


def _safe_json_loads(raw: Any, *, default: Any = None) -> Any:
    """Parse JSON safely; return default on any failure."""
    if raw is None:
        return default
    value = raw
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        value = stripped
    try:
        return json.loads(value)
    except Exception:
        try:
            text = str(value)
            preview = text if len(text) <= 120 else f"{text[:117]}..."
            print(f"[WARN] safe_json_loads: failed to parse JSON, returning default. raw={preview!r}")
        except Exception:
            print("[WARN] safe_json_loads: failed to parse JSON; unable to render raw value")
        return default


def _extract_metric_keys(raw_value: Any) -> set[str]:
    keys: set[str] = set()
    if raw_value is None:
        return keys
    value = raw_value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return keys
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError:
            keys.add(s)
        else:
            value = parsed
    if isinstance(value, dict):
        for key in value.keys():
            if key is None:
                continue
            text = str(key).strip()
            if text:
                keys.add(text)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    keys.add(text)
            elif isinstance(item, dict):
                sub = item.get("key")
                if sub:
                    text = str(sub).strip()
                    if text:
                        keys.add(text)
    return keys


def _resolve_metric_id(conn: sqlite3.Connection, raw_key: Any) -> Optional[int]:
    key = _ensure_metric_key(conn, raw_key)
    if key is None:
        return None
    row = conn.execute("SELECT id FROM ai_metrics WHERE key=?", (key,)).fetchone()
    if not row:
        return None
    return int(row[0])


def _load_metric_defaults(conn: sqlite3.Connection, allowed_keys: Optional[set[str]] = None) -> Dict[str, float]:
    metrics = _list_active_metrics(conn)
    if allowed_keys:
        metrics = [m for m in metrics if m.get("key") in allowed_keys]
    return {
        metric["key"]: float(metric.get("default_weight") or 0.0)
        for metric in metrics
    }


def _list_active_metrics(conn: sqlite3.Connection) -> list[dict]:
    try:
        rows = conn.execute(
            """
            SELECT key, label_zh, default_weight, sort_order
            FROM ai_metrics
            WHERE active = 1
            ORDER BY sort_order ASC, id ASC
            """
        ).fetchall()
    except sqlite3.OperationalError:
        return [
            {
                "key": str(metric["key"]),
                "label_zh": str(metric["label_zh"]),
                "default_weight": float(metric.get("default_weight") or 0.0),
                "sort_order": int(metric.get("sort_order") or 0),
            }
            for metric in DEFAULT_METRICS
        ]
    if not rows:
        return [
            {
                "key": str(metric["key"]),
                "label_zh": str(metric["label_zh"]),
                "default_weight": float(metric.get("default_weight") or 0.0),
                "sort_order": int(metric.get("sort_order") or 0),
            }
            for metric in DEFAULT_METRICS
        ]
    return [
        {
            "key": str(row[0]),
            "label_zh": str(row[1]),
            "default_weight": float(row[2] or 0.0),
            "sort_order": int(row[3] or 0),
        }
        for row in rows
    ]


def _fetch_metric_weights(conn: sqlite3.Connection, pipeline_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT m.key, w.weight, w.enabled
        FROM pipeline_writer_metric_weights AS w
        JOIN ai_metrics AS m ON m.id = w.metric_id
        WHERE w.pipeline_id=?
        ORDER BY m.sort_order ASC, m.id ASC
        """,
        (pipeline_id,),
    ).fetchall()
    return [
        {"key": str(row[0]), "weight": float(row[1]), "enabled": int(row[2] or 0)}
        for row in rows
    ]


def fetch_pipeline_list(conn: sqlite3.Connection) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute(
        """
        WITH latest_writer AS (
          SELECT pipeline_id, MAX(rowid) AS rid
          FROM pipeline_writers
          GROUP BY pipeline_id
        )
        SELECT p.id, p.name, p.enabled, p.description, p.updated_at, p.owner_user_id, p.debug_enabled, p.weekdays_json,
               p.pipeline_class_id, p.evaluator_key,
               u.name AS owner_user_name, u.email AS owner_user_email,
               w.type AS writer_type, w.hours AS writer_hours,
               CASE WHEN e.pipeline_id IS NOT NULL THEN 'email'
                    WHEN f.pipeline_id IS NOT NULL THEN 'feishu'
                    ELSE NULL END AS delivery_kind
        FROM pipelines AS p
        LEFT JOIN users AS u ON u.id = p.owner_user_id
        LEFT JOIN latest_writer lw ON lw.pipeline_id = p.id
        LEFT JOIN pipeline_writers AS w ON w.rowid = lw.rid
        LEFT JOIN pipeline_deliveries_email AS e ON e.pipeline_id = p.id
        LEFT JOIN pipeline_deliveries_feishu AS f ON f.pipeline_id = p.id
        GROUP BY p.id
        ORDER BY p.id DESC
        """
    ).fetchall()
    result: list[dict] = []
    from .domain.weekday import to_tag as _weekday_to_tag

    for r in rows:
        # Derive weekday summary tag via domain helper
        wjson = r["weekdays_json"]
        try:
            days = _parse_weekdays_text(wjson)
            weekday_tag: str | None = _weekday_to_tag(days)
        except Exception:
            weekday_tag = None
        result.append({
            "id": int(r["id"]),
            "name": r["name"],
            "enabled": int(r["enabled"]),
            "description": r["description"] if r["description"] is not None else "",
            "updated_at": r["updated_at"],
            "owner_user_id": int(r["owner_user_id"]) if r["owner_user_id"] is not None else None,
            "owner_user_name": r["owner_user_name"],
            "owner_user_email": r["owner_user_email"],
            "pipeline_class_id": int(r["pipeline_class_id"]) if r["pipeline_class_id"] is not None else None,
            "evaluator_key": r["evaluator_key"],
            "writer_type": r["writer_type"],
            "writer_hours": r["writer_hours"],
            "delivery_kind": r["delivery_kind"],
            "debug_enabled": int(r["debug_enabled"]) if r["debug_enabled"] is not None else 0,
            "weekday_tag": weekday_tag,
        })
    return result


def _parse_weekdays_text(raw: Any) -> Optional[list[int]]:
    if raw is None:
        return None
    try:
        parsed = json.loads(str(raw))
    except Exception:
        return None
    if not isinstance(parsed, list):
        return None
    vals: list[int] = []
    for x in parsed:
        try:
            xi = int(x)
        except Exception:
            continue
        if 1 <= xi <= 7:
            vals.append(xi)
    return vals


def fetch_pipeline(conn: sqlite3.Connection, pid: int) -> Optional[dict]:
    cur = conn.cursor()
    p = cur.execute(
        "SELECT id, name, enabled, COALESCE(description,'') AS description, owner_user_id, COALESCE(debug_enabled,0) AS debug_enabled, weekdays_json, pipeline_class_id, evaluator_key FROM pipelines WHERE id=?",
        (pid,),
    ).fetchone()
    if not p:
        return None
    allowed_metric_keys = get_allowed_metric_keys(conn, p["evaluator_key"] or "news_evaluator")
    f = cur.execute(
        "SELECT all_categories, categories_json, all_src, include_src_json FROM pipeline_filters WHERE pipeline_id=? ORDER BY rowid DESC LIMIT 1",
        (pid,),
    ).fetchone()
    w = cur.execute(
        "SELECT type, hours, COALESCE(weights_json,''), COALESCE(bonus_json,''), limit_per_category, per_source_cap FROM pipeline_writers WHERE pipeline_id=? ORDER BY rowid DESC LIMIT 1",
        (pid,),
    ).fetchone()
    e = cur.execute(
        "SELECT email, subject_tpl FROM pipeline_deliveries_email WHERE pipeline_id=?",
        (pid,),
    ).fetchone()
    fs = cur.execute(
        "SELECT app_id, app_secret, to_all_chat, chat_id, COALESCE(title_tpl,''), to_all, COALESCE(content_json,'') FROM pipeline_deliveries_feishu WHERE pipeline_id=?",
        (pid,),
    ).fetchone()

    filters = None
    if f:
        filters = {
            "all_categories": int(f[0]),
            "categories_json": _safe_json_loads(f[1]),
            "all_src": int(f[2]),
            "include_src_json": _safe_json_loads(f[3]),
        }

    writer = None
    if w:
        defaults = _load_metric_defaults(conn, allowed_metric_keys if allowed_metric_keys else None)
        normalized_weights = _normalize_weights_json(conn, w[2])
        weights_dict: Dict[str, float] = defaults.copy()
        if normalized_weights:
            try:
                weights_dict = json.loads(normalized_weights)
            except json.JSONDecodeError:
                weights_dict = defaults.copy()
            else:
                if not isinstance(weights_dict, dict):
                    weights_dict = defaults.copy()
        if allowed_metric_keys and weights_dict:
            weights_dict = {k: v for k, v in weights_dict.items() if k in allowed_metric_keys}
        else:
            weights_dict = defaults.copy()
        writer = {
            "type": str(w[0] or ""),
            "hours": int(w[1] or 24),
            "weights_json": weights_dict,
            "bonus_json": _safe_json_loads(w[3]),
            "limit_per_category": _normalize_limit_map(w[4]),
            "per_source_cap": int(w[5]) if w[5] is not None else None,
            "metric_weights": _fetch_metric_weights(conn, pid),
        }
        if allowed_metric_keys and isinstance(writer["metric_weights"], list):
            writer["metric_weights"] = [
                row for row in writer["metric_weights"] if row.get("key") in allowed_metric_keys
            ]
        # Provide effective defaults for editing convenience
        if writer["limit_per_category"] is None:
            writer["limit_per_category"] = {"default": 10}
        if writer["per_source_cap"] is None or (isinstance(writer["per_source_cap"], int) and writer["per_source_cap"] <= 0):
            writer["per_source_cap"] = 3
        if writer["weights_json"] is None:
            writer["weights_json"] = defaults.copy()
        if writer["bonus_json"] is None:
            writer["bonus_json"] = DEFAULT_SOURCE_BONUS.copy()

    delivery: Optional[dict] = None
    if e:
        delivery = {
            "kind": "email",
            "email": e[0],
            "subject_tpl": e[1],
        }
    elif fs:
        delivery = {
            "kind": "feishu",
            "app_id": fs[0],
            "app_secret": fs[1],
            "to_all_chat": int(fs[2] or 0),
            "chat_id": fs[3],
            "title_tpl": fs[4],
            "to_all": int(fs[5] or 0),
            "content_json": _safe_json_loads(fs[6]),
        }

    return {
        "pipeline": {
            "id": int(p["id"]),
            "name": p["name"],
            "enabled": int(p["enabled"]),
            "description": p["description"],
            "owner_user_id": int(p["owner_user_id"]) if p["owner_user_id"] is not None else None,
            "pipeline_class_id": int(p["pipeline_class_id"]) if p["pipeline_class_id"] is not None else None,
            "evaluator_key": p["evaluator_key"],
            "debug_enabled": int(p["debug_enabled"]) if p["debug_enabled"] is not None else 0,
            "weekdays_json": _parse_weekdays_text(p["weekdays_json"]) if "weekdays_json" in p.keys() else None,
        },
        "filters": filters,
        "writer": writer,
        "delivery": delivery,
    }


def _to_json_text(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, (int, float, str)):
        return str(val)
    return None


def create_or_update_pipeline(
    conn: sqlite3.Connection,
    payload: dict,
    pid: Optional[int] = None,
    *,
    owner_user_id: Optional[int] = None,
    current_user: Optional[dict] = None,
) -> int:
    rules, whitelist_map, whitelist_detail = _load_visibility_maps(conn)
    preloaded_visibility = (rules, whitelist_map, whitelist_detail)
    try:
        is_admin = int(current_user.get("is_admin", 0)) == 1 if current_user else False
    except Exception:
        is_admin = False
    cur = conn.cursor()
    base = payload.get("pipeline") or {}
    existing_class_id: Optional[int] = None
    existing_evaluator_key: Optional[str] = None
    if pid is not None:
        try:
            existed_row = cur.execute(
                "SELECT pipeline_class_id, evaluator_key FROM pipelines WHERE id=?",
                (pid,),
            ).fetchone()
        except sqlite3.OperationalError:
            existed_row = None
        if existed_row:
            if existed_row["pipeline_class_id"] is not None:
                existing_class_id = int(existed_row["pipeline_class_id"])
            if existed_row["evaluator_key"] is not None:
                existing_evaluator_key = str(existed_row["evaluator_key"]).strip() or None
    # Observe missing vs explicit values for partial updates
    raw_name = base.get("name", _MISSING)
    raw_enabled = base.get("enabled", _MISSING)
    raw_description = base.get("description", _MISSING)
    raw_pipeline_class = base.get("pipeline_class_id", _MISSING)
    raw_evaluator_key = base.get("evaluator_key", _MISSING)
    evaluator_key_provided = raw_evaluator_key is not _MISSING
    # Compute params for insert/update
    name_param: Optional[str]
    if raw_name is _MISSING:
        name_param = None
    else:
        name_param = str(raw_name or "").strip()
    if raw_enabled is _MISSING:
        enabled_param: Optional[int] = None
    else:
        try:
            enabled_param = 1 if int(raw_enabled) else 0
        except (TypeError, ValueError):
            enabled_param = 0
    if raw_description is _MISSING:
        description_param: Optional[str] = None
    else:
        description_param = str(raw_description or "")
    # Normalize pipeline_class_id (allow missing)
    class_provided = raw_pipeline_class is not _MISSING
    if raw_pipeline_class is _MISSING:
        pipeline_class_param: Optional[int] = None
    else:
        try:
            pipeline_class_param = int(raw_pipeline_class)
        except (TypeError, ValueError):
            pipeline_class_param = None
    evaluator_key_explicit: Optional[str]
    if evaluator_key_provided:
        ek = str(raw_evaluator_key or "").strip()
        evaluator_key_explicit = ek if ek else None
    else:
        evaluator_key_explicit = None
    # Only update debug flag when explicitly provided; default OFF for new
    raw_debug = base.get("debug_enabled")
    debug_enabled_param: Optional[int]
    if raw_debug is None:
        debug_enabled_param = None
    else:
        try:
            debug_enabled_param = 1 if int(raw_debug) else 0
        except (TypeError, ValueError):
            debug_enabled_param = 0
    # Backward compatible defaults for inserts
    name_insert = name_param if name_param is not None else ""
    enabled_insert = enabled_param if enabled_param is not None else 1
    description_insert = description_param if description_param is not None else ""
    pipeline_class_insert: Optional[int]
    if pid is None:
        pipeline_class_insert = pipeline_class_param if pipeline_class_param is not None else None
        if pipeline_class_insert is None:
            try:
                row = cur.execute(
                    "SELECT id FROM pipeline_classes WHERE key='general_news' ORDER BY id LIMIT 1"
                ).fetchone()
                if row:
                    pipeline_class_insert = int(row[0])
                else:
                    row_any = cur.execute("SELECT id FROM pipeline_classes ORDER BY id LIMIT 1").fetchone()
                    if row_any:
                        pipeline_class_insert = int(row_any[0])
            except sqlite3.OperationalError:
                pipeline_class_insert = None
    else:
        if class_provided:
            if pipeline_class_param is None:
                raise ValueError("管线类别无效")
            pipeline_class_insert = pipeline_class_param
        else:
            pipeline_class_insert = existing_class_id
    # Normalize weekdays_json (list[int] 1..7) → JSON text or NULL; preserve if MISSING
    raw_weekdays = base.get("weekdays_json", _MISSING)
    weekdays_norm: object | None
    if raw_weekdays is _MISSING:
        weekdays_norm = _MISSING
    else:
        if raw_weekdays is None or raw_weekdays == "":
            weekdays_norm = None
        else:
            if isinstance(raw_weekdays, str):
                try:
                    parsed = json.loads(raw_weekdays)
                except Exception:
                    parsed = None
            else:
                parsed = raw_weekdays
            if isinstance(parsed, list):
                vals: list[int] = []
                for x in parsed:
                    try:
                        xi = int(x)
                    except Exception:
                        continue
                    if 1 <= xi <= 7:
                        vals.append(xi)
                weekdays_norm = json.dumps(vals, ensure_ascii=False)
            else:
                weekdays_norm = None
    # Prefer explicit owner in payload, fallback to parameter
    raw_owner = base.get("owner_user_id")
    owner_id: Optional[int] = None
    if raw_owner is not None and str(raw_owner).strip() != "":
        try:
            owner_id = int(raw_owner)
        except (TypeError, ValueError):
            owner_id = None
    if owner_id is None:
        owner_id = owner_user_id

    # Resolve pipeline class & its constraints
    if pipeline_class_insert is None:
        raise ValueError("缺少管线类别")
    class_changed = False
    if pid is not None and class_provided:
        class_changed = (existing_class_id is None) or (int(pipeline_class_insert) != int(existing_class_id))
    class_row = cur.execute(
        "SELECT id, key, enabled FROM pipeline_classes WHERE id=?",
        (pipeline_class_insert,),
    ).fetchone()
    if not class_row:
        raise ValueError("未找到管线类别")
    if int(class_row["enabled"] or 0) == 0:
        raise ValueError("管线类别未启用")
    class_key = str(class_row["key"] or "")
    if not is_admin:
        allowed_class, _reason_class = can_access_resource(
            conn, "pipeline_class", class_key, current_user, preloaded=preloaded_visibility
        )
        if not allowed_class:
            raise ValueError("无权访问该管线类别")
    allowed_cats = {
        str(row[0])
        for row in cur.execute(
            "SELECT category_key FROM pipeline_class_categories WHERE pipeline_class_id=?",
            (pipeline_class_insert,),
        ).fetchall()
    }
    allowed_eval_rows = cur.execute(
        "SELECT evaluator_key FROM pipeline_class_evaluators WHERE pipeline_class_id=? ORDER BY rowid",
        (pipeline_class_insert,),
    ).fetchall()
    allowed_evals_list = [str(row[0]) for row in allowed_eval_rows if row and row[0]]
    allowed_evals = set(allowed_evals_list)
    default_allowed_evaluator = allowed_evals_list[0] if allowed_evals_list else None
    allowed_writers = {
        str(row[0])
        for row in cur.execute(
            "SELECT writer_type FROM pipeline_class_writers WHERE pipeline_class_id=?",
            (pipeline_class_insert,),
        ).fetchall()
    }
    evaluator_fallback = default_allowed_evaluator or "news_evaluator"
    if evaluator_key_explicit:
        final_evaluator_key = evaluator_key_explicit
    else:
        if pid is not None and not evaluator_key_provided and existing_evaluator_key and not class_changed:
            final_evaluator_key = existing_evaluator_key
        else:
            final_evaluator_key = evaluator_fallback
    if allowed_evals and final_evaluator_key not in allowed_evals:
        if default_allowed_evaluator and default_allowed_evaluator in allowed_evals:
            final_evaluator_key = default_allowed_evaluator
        else:
            raise ValueError("评估器不在该管线类别允许列表中")
    if not is_admin:
        allowed_eval, _reason_eval = can_access_resource(
            conn, "evaluator", final_evaluator_key, current_user, preloaded=preloaded_visibility
        )
        if not allowed_eval:
            raise ValueError("无权使用该评估器")
    allowed_metric_keys = get_allowed_metric_keys(conn, final_evaluator_key)
    evaluator_key_insert = final_evaluator_key
    should_update_evaluator = (
        pid is None
        or evaluator_key_provided
        or class_changed
        or (existing_evaluator_key or "") != final_evaluator_key
    )
    evaluator_key_param = final_evaluator_key if should_update_evaluator else None
    # Normalize filters early for validation
    filters_payload = payload.get("filters") or {}
    all_categories_flag = 1
    try:
        all_categories_flag = 1 if int(filters_payload.get("all_categories", 1)) else 0
    except (TypeError, ValueError):
        all_categories_flag = 1
    categories_selected = _dedupe_str_list(filters_payload.get("categories_json") or [])
    include_src_selected = _dedupe_str_list(filters_payload.get("include_src_json") or [])
    source_cat_map = {
        row[0]: row[1]
        for row in cur.execute("SELECT key, category_key FROM sources").fetchall()
    }
    if all_categories_flag == 1:
        categories_selected = []
        include_src_selected = []
    else:
        for cat in categories_selected:
            if allowed_cats and cat not in allowed_cats:
                raise ValueError(f"类别 {cat} 不在该管线类别允许范围内")
        for src in include_src_selected:
            if src not in source_cat_map:
                raise ValueError(f"未找到来源：{src}")
            cat_key = source_cat_map[src]
            if allowed_cats and cat_key not in allowed_cats:
                raise ValueError(f"来源 {src} 的分类 {cat_key} 不在该管线类别允许范围内")
    # Validate writer type
    writer_payload = payload.get("writer") or {}
    writer_type_val = str(writer_payload.get("type") or "").strip()
    if writer_type_val and allowed_writers and writer_type_val not in allowed_writers:
        raise ValueError("Writer 类型不在该管线类别允许范围内")
    if writer_type_val and not is_admin:
        allowed_writer, _reason_writer = can_access_resource(
            conn, "writer_type", writer_type_val, current_user, preloaded=preloaded_visibility
        )
        if not allowed_writer:
            raise ValueError("无权使用该 Writer 类型")

    if pid is None:
        if weekdays_norm is _MISSING:
            cur.execute(
                "INSERT INTO pipelines (name, enabled, description, owner_user_id, debug_enabled, pipeline_class_id, evaluator_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    name_insert,
                    enabled_insert,
                    description_insert,
                    owner_id,
                    debug_enabled_param if debug_enabled_param is not None else 0,
                    pipeline_class_insert,
                    evaluator_key_insert,
                ),
            )
        else:
            if _get_env_bool("DEBUG_WEEKDAY", False):
                try:
                    print(f"[DEBUG] insert pipeline weekdays_json={weekdays_norm}")
                except Exception:
                    pass
            cur.execute(
                "INSERT INTO pipelines (name, enabled, weekdays_json, description, owner_user_id, debug_enabled, pipeline_class_id, evaluator_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name_insert,
                    enabled_insert,
                    weekdays_norm,
                    description_insert,
                    owner_id,
                    debug_enabled_param if debug_enabled_param is not None else 0,
                    pipeline_class_insert,
                    evaluator_key_insert,
                ),
            )
        pid = int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])
    else:
        # Build dynamic update using COALESCE to preserve missing fields
        if weekdays_norm is _MISSING:
            cur.execute(
                "UPDATE pipelines SET name=COALESCE(?, name), enabled=COALESCE(?, enabled), description=COALESCE(?, description), owner_user_id=COALESCE(?, owner_user_id), debug_enabled=COALESCE(?, debug_enabled), pipeline_class_id=COALESCE(?, pipeline_class_id), evaluator_key=COALESCE(?, evaluator_key), updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (
                    name_param,
                    enabled_param,
                    description_param,
                    owner_id,
                    debug_enabled_param,
                    pipeline_class_param,
                    evaluator_key_param,
                    pid,
                ),
            )
        else:
            if _get_env_bool("DEBUG_WEEKDAY", False):
                try:
                    print(f"[DEBUG] update pipeline pid={pid} weekdays_json={weekdays_norm}")
                except Exception:
                    pass
            cur.execute(
                "UPDATE pipelines SET name=COALESCE(?, name), enabled=COALESCE(?, enabled), weekdays_json=?, description=COALESCE(?, description), owner_user_id=COALESCE(?, owner_user_id), debug_enabled=COALESCE(?, debug_enabled), pipeline_class_id=COALESCE(?, pipeline_class_id), evaluator_key=COALESCE(?, evaluator_key), updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (
                    name_param,
                    enabled_param,
                    weekdays_norm,
                    description_param,
                    owner_id,
                    debug_enabled_param,
                    pipeline_class_param,
                    evaluator_key_param,
                    pid,
                ),
            )

    # filters
    f = payload.get("filters") or {}
    if f:
        # replace semantics
        cur.execute("DELETE FROM pipeline_filters WHERE pipeline_id=?", (pid,))
        cur.execute(
            "INSERT OR REPLACE INTO pipeline_filters (pipeline_id, all_categories, categories_json, all_src, include_src_json) VALUES (?, ?, ?, ?, ?)",
            (
                pid,
                all_categories_flag,
                _to_json_text(categories_selected),
                1,
                _to_json_text(include_src_selected),
            ),
        )

    # writer
    w = writer_payload
    if w:
        requested_metric_keys: set[str] = set()
        requested_metric_keys |= _extract_metric_keys(w.get("weights_json"))
        requested_metric_keys |= _extract_metric_keys(w.get("metric_weights") or [])
        if allowed_metric_keys and requested_metric_keys and not requested_metric_keys.issubset(allowed_metric_keys):
            raise ValueError("存在不被评估器允许的指标")
        cur.execute("DELETE FROM pipeline_writers WHERE pipeline_id=?", (pid,))
        limit_map = _normalize_limit_map(w.get("limit_per_category"))
        weights_json_norm = _normalize_weights_json(conn, w.get("weights_json"))
        cur.execute(
            "INSERT OR REPLACE INTO pipeline_writers (pipeline_id, type, hours, weights_json, bonus_json, limit_per_category, per_source_cap) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                pid,
                str(w.get("type") or ""),
                int(w.get("hours") or 24),
                weights_json_norm,
                _to_json_text(w.get("bonus_json")),
                _limit_map_to_json(limit_map),
                int(w.get("per_source_cap")) if w.get("per_source_cap") is not None else None,
            ),
        )
        cur.execute("DELETE FROM pipeline_writer_metric_weights WHERE pipeline_id=?", (pid,))
        metric_weights_payload = w.get("metric_weights") or []
        if isinstance(metric_weights_payload, list):
            rows_to_insert: list[Tuple[int, int, float, int]] = []
            for item in metric_weights_payload:
                if not isinstance(item, dict):
                    continue
                metric_id = _resolve_metric_id(conn, item.get("key"))
                if metric_id is None:
                    continue
                try:
                    weight_val = float(item.get("weight"))
                except (TypeError, ValueError):
                    continue
                enabled_flag = 1 if int(item.get("enabled", 1) or 0) else 0
                rows_to_insert.append((pid, metric_id, weight_val, enabled_flag))
            if rows_to_insert:
                cur.executemany(
                    """
                    INSERT OR REPLACE INTO pipeline_writer_metric_weights (pipeline_id, metric_id, weight, enabled)
                    VALUES (?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )

    # delivery
    d = payload.get("delivery") or {}
    if d:
        kind = str(d.get("kind") or "").strip().lower()
        if kind == "email":
            cur.execute("DELETE FROM pipeline_deliveries_feishu WHERE pipeline_id=?", (pid,))
            cur.execute("DELETE FROM pipeline_deliveries_email WHERE pipeline_id=?", (pid,))
            cur.execute(
                "INSERT OR REPLACE INTO pipeline_deliveries_email (pipeline_id, email, subject_tpl) VALUES (?, ?, ?)",
                (
                    pid,
                    str(d.get("email") or ""),
                    _normalize_email_subject_tpl(d.get("subject_tpl")),
                ),
            )
        elif kind == "feishu":
            cur.execute("DELETE FROM pipeline_deliveries_email WHERE pipeline_id=?", (pid,))
            cur.execute("DELETE FROM pipeline_deliveries_feishu WHERE pipeline_id=?", (pid,))
            cur.execute(
                "INSERT OR REPLACE INTO pipeline_deliveries_feishu (pipeline_id, app_id, app_secret, to_all_chat, chat_id, title_tpl, to_all, content_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pid,
                    str(d.get("app_id") or ""),
                    str(d.get("app_secret") or ""),
                    int(d.get("to_all_chat") or 0),
                    (str(d.get("chat_id") or "") or None),
                    str(d.get("title_tpl") or "通知"),
                    int(d.get("to_all") or 0),
                    _to_json_text(d.get("content_json")),
                ),
            )

    conn.commit()
    return int(pid)


# -------------------- Auth Helpers --------------------

def _normalize_email(email: str | bytes | None) -> str:
    if email is None:
        return ""
    if isinstance(email, (bytes, bytearray)):
        email = email.decode("utf-8", errors="ignore")
    return str(email).strip().lower()


def get_user_by_email(conn: sqlite3.Connection, email: str) -> Optional[dict]:
    norm = _normalize_email(email)
    row = conn.execute(
        "SELECT id, email, name, is_admin, enabled, avatar_url, created_at, verified_at, last_login_at FROM users WHERE email=?",
        (norm,),
    ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "email": row["email"],
        "name": row["name"],
        "is_admin": int(row["is_admin"] or 0),
        "enabled": int(row["enabled"] or 0),
        "avatar_url": row["avatar_url"],
        "created_at": row["created_at"],
        "verified_at": row["verified_at"],
        "last_login_at": row["last_login_at"],
    }


def get_user_by_id(conn: sqlite3.Connection, uid: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT id, email, name, is_admin, enabled, avatar_url, created_at, verified_at, last_login_at FROM users WHERE id=?",
        (uid,),
    ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "email": row["email"],
        "name": row["name"],
        "is_admin": int(row["is_admin"] or 0),
        "enabled": int(row["enabled"] or 0),
        "avatar_url": row["avatar_url"],
        "created_at": row["created_at"],
        "verified_at": row["verified_at"],
        "last_login_at": row["last_login_at"],
    }


def get_user_push_state(conn: sqlite3.Connection, uid: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT manual_push_count, manual_push_date, manual_push_last_at FROM users WHERE id=?",
        (uid,),
    ).fetchone()
    if not row:
        return None
    return {
        "manual_push_count": int(row["manual_push_count"] or 0),
        "manual_push_date": row["manual_push_date"],
        "manual_push_last_at": row["manual_push_last_at"],
    }


def update_user_push_state(conn: sqlite3.Connection, uid: int, *, count: int, date_str: str) -> None:
    conn.execute(
        "UPDATE users SET manual_push_count=?, manual_push_date=?, manual_push_last_at=CURRENT_TIMESTAMP WHERE id=?",
        (int(count), date_str, int(uid)),
    )
    conn.commit()


def list_users(
    conn: sqlite3.Connection,
    *,
    offset: int = 0,
    limit: int = 20,
    q: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> list[dict]:
    sql = (
        "SELECT id, email, name, is_admin, enabled, avatar_url, created_at, verified_at, last_login_at "
        "FROM users WHERE 1=1"
    )
    params: list[object] = []
    if q:
        like = f"%{str(q).strip().lower()}%"
        sql += " AND (lower(email) LIKE ? OR lower(name) LIKE ?)"
        params.extend([like, like])
    if start:
        sql += " AND created_at >= ?"
        params.append(start)
    if end:
        sql += " AND created_at <= ?"
        params.append(end)
    sql += " ORDER BY id LIMIT ? OFFSET ?"
    params.extend([int(limit), int(offset)])
    rows = conn.execute(sql, params).fetchall()
    items: list[dict] = []
    for r in rows:
        items.append(
            {
                "id": int(r["id"]),
                "email": r["email"],
                "name": r["name"],
                "is_admin": int(r["is_admin"] or 0),
                "enabled": int(r["enabled"] or 0),
                "avatar_url": r["avatar_url"],
                "created_at": r["created_at"],
                "verified_at": r["verified_at"],
                "last_login_at": r["last_login_at"],
            }
        )
    return items


def count_users(
    conn: sqlite3.Connection,
    *,
    q: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> int:
    sql = "SELECT COUNT(1) FROM users WHERE 1=1"
    params: list[object] = []
    if q:
        like = f"%{str(q).strip().lower()}%"
        sql += " AND (lower(email) LIKE ? OR lower(name) LIKE ?)"
        params.extend([like, like])
    if start:
        sql += " AND created_at >= ?"
        params.append(start)
    if end:
        sql += " AND created_at <= ?"
        params.append(end)
    return int(conn.execute(sql, params).fetchone()[0])


def search_users(conn: sqlite3.Connection, keyword: str, *, limit: int = 20) -> list[dict]:
    q = (keyword or "").strip()
    params: list[object] = []
    sql = (
        "SELECT id, email, name, is_admin, enabled, avatar_url "
        "FROM users WHERE 1=1"
    )
    if q:
        like = f"%{q.lower()}%"
        sql += " AND (lower(email) LIKE ? OR lower(name) LIKE ?"
        params.extend([like, like])
        if q.isdigit():
            sql += " OR id = ?"
            params.append(int(q))
        sql += ")"
    sql += " ORDER BY id LIMIT ?"
    params.append(int(limit))
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            "id": int(r["id"]),
            "email": r["email"],
            "name": r["name"],
            "is_admin": int(r["is_admin"] or 0),
            "enabled": int(r["enabled"] or 0),
            "avatar_url": r["avatar_url"],
        }
        for r in rows
    ]


def update_user(
    conn: sqlite3.Connection,
    uid: int,
    *,
    name: Optional[str] = None,
    is_admin: Optional[int] = None,
    enabled: Optional[int] = None,
) -> None:
    sets: list[str] = []
    params: list[object] = []
    if name is not None:
        sets.append("name=?")
        params.append(str(name))
    if is_admin is not None:
        try:
            flag = 1 if int(is_admin) else 0
        except (TypeError, ValueError):
            flag = 0
        sets.append("is_admin=?")
        params.append(flag)
    if enabled is not None:
        try:
            eflag = 1 if int(enabled) else 0
        except (TypeError, ValueError):
            eflag = 0
        sets.append("enabled=?")
        params.append(eflag)
    if not sets:
        return
    sql = f"UPDATE users SET {' ,'.join(sets)} WHERE id=?"
    params.append(int(uid))
    conn.execute(sql, params)
    conn.commit()


def fetch_pipeline_list_by_owner(conn: sqlite3.Connection, owner_user_id: int) -> list[dict]:
    rows = conn.execute(
        """
        WITH lw AS (
            SELECT pipeline_id AS pid, rowid AS rid
            FROM pipeline_writers
        )
        SELECT
            p.id, p.name, p.enabled, p.updated_at, p.owner_user_id, p.debug_enabled,
            w.type AS writer_type, w.hours AS writer_hours,
            CASE WHEN e.id IS NOT NULL THEN 'email'
                 WHEN f.id IS NOT NULL THEN 'feishu'
                 ELSE NULL END AS delivery_kind
        FROM pipelines AS p
        LEFT JOIN lw ON lw.pid = p.id
        LEFT JOIN pipeline_writers AS w ON w.rowid = lw.rid
        LEFT JOIN pipeline_deliveries_email AS e ON e.pipeline_id = p.id
        LEFT JOIN pipeline_deliveries_feishu AS f ON f.pipeline_id = p.id
        WHERE p.owner_user_id = ?
        GROUP BY p.id
        ORDER BY p.id DESC
        """,
        (int(owner_user_id),),
    ).fetchall()
    result: list[dict] = []
    for r in rows:
        result.append(
            {
                "id": int(r["id"]),
                "name": r["name"],
                "enabled": int(r["enabled"]),
                "description": None,
                "updated_at": r["updated_at"],
                "owner_user_id": int(r["owner_user_id"]) if r["owner_user_id"] is not None else None,
                "writer_type": r["writer_type"],
                "writer_hours": r["writer_hours"],
                "delivery_kind": r["delivery_kind"],
                "debug_enabled": int(r["debug_enabled"]) if r["debug_enabled"] is not None else 0,
            }
        )
    return result


def create_user(conn: sqlite3.Connection, *, email: str, name: str, is_admin: int = 0, verified: bool = True) -> int:
    norm = _normalize_email(email)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (email, name, is_admin, enabled, verified_at) VALUES (?, ?, ?, 1, CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE NULL END)",
        (norm, name.strip() or norm, 1 if is_admin else 0, 1 if verified else 0),
    )
    conn.commit()
    return int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])


def create_session(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    user_id: int,
    token_hash: str,
    expires_at: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO user_sessions (id, user_id, token_hash, expires_at, ip, user_agent)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (session_id, user_id, token_hash, expires_at, ip, user_agent),
    )
    conn.commit()


def get_session_with_user(conn: sqlite3.Connection, token_hash: str) -> Optional[dict]:
    row = conn.execute(
        """
        SELECT s.id, s.user_id, s.created_at, s.last_seen_at, s.expires_at, s.revoked_at,
               u.email, u.name, u.is_admin, u.enabled
        FROM user_sessions AS s
        JOIN users AS u ON u.id = s.user_id
        WHERE s.token_hash=?
        """,
        (token_hash,),
    ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "user_id": int(row["user_id"]),
        "created_at": row["created_at"],
        "last_seen_at": row["last_seen_at"],
        "expires_at": row["expires_at"],
        "revoked_at": row["revoked_at"],
        "user": {
            "id": int(row["user_id"]),
            "email": row["email"],
            "name": row["name"],
            "is_admin": int(row["is_admin"] or 0),
            "enabled": int(row["enabled"] or 0),
        },
    }


def touch_session(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute(
        "UPDATE user_sessions SET last_seen_at=CURRENT_TIMESTAMP WHERE id=?",
        (session_id,),
    )
    conn.commit()


def revoke_session(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute(
        "UPDATE user_sessions SET revoked_at=CURRENT_TIMESTAMP WHERE id=?",
        (session_id,),
    )
    conn.commit()


def revoke_sessions_for_user(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE user_sessions SET revoked_at=CURRENT_TIMESTAMP WHERE user_id=? AND revoked_at IS NULL",
        (int(user_id),),
    )
    conn.commit()


def set_user_last_login(conn: sqlite3.Connection, uid: int) -> None:
    conn.execute(
        "UPDATE users SET last_login_at=CURRENT_TIMESTAMP WHERE id=?",
        (uid,),
    )
    conn.commit()


def get_active_code(conn: sqlite3.Connection, email: str, purpose: str) -> Optional[sqlite3.Row]:
    norm = _normalize_email(email)
    row = conn.execute(
        """
        SELECT * FROM auth_email_codes
        WHERE email=? AND purpose=? AND consumed_at IS NULL AND expires_at > CURRENT_TIMESTAMP
        ORDER BY id DESC
        LIMIT 1
        """,
        (norm, purpose),
    ).fetchone()
    return row


def _get_unconsumed_code(conn: sqlite3.Connection, email: str, purpose: str) -> Optional[sqlite3.Row]:
    norm = _normalize_email(email)
    row = conn.execute(
        """
        SELECT * FROM auth_email_codes
        WHERE email=? AND purpose=? AND consumed_at IS NULL
        ORDER BY id DESC
        LIMIT 1
        """,
        (norm, purpose),
    ).fetchone()
    return row


def upsert_email_code(
    conn: sqlite3.Connection,
    *,
    email: str,
    purpose: str,
    code_hash: str,
    ttl_seconds: int,
    max_attempts: int,
    ip: str | None,
    user_agent: str | None,
    user_id: Optional[int] = None,
) -> None:
    norm = _normalize_email(email)
    existing = get_active_code(conn, norm, purpose)
    if existing is not None:
        conn.execute(
            """
            UPDATE auth_email_codes
            SET code_hash=?, expires_at=datetime('now', ?||' seconds'), resent_count=resent_count+1, user_id=COALESCE(?, user_id)
            WHERE id=?
            """,
            (code_hash, ttl_seconds, user_id, int(existing["id"])),
        )
    else:
        # If there is any unconsumed (even expired) record, reuse it to avoid partial index unique conflicts.
        pending = _get_unconsumed_code(conn, norm, purpose)
        if pending is not None:
            conn.execute(
                """
                UPDATE auth_email_codes
                SET code_hash=?, expires_at=datetime('now', ?||' seconds'), attempt_count=0,
                    resent_count=resent_count+1, user_id=COALESCE(?, user_id)
                WHERE id=?
                """,
                (code_hash, ttl_seconds, user_id, int(pending["id"]))
            )
        else:
            conn.execute(
                """
                INSERT INTO auth_email_codes (email, user_id, purpose, code_hash, expires_at, max_attempts, created_ip, user_agent)
                VALUES (?, ?, ?, ?, datetime('now', ?||' seconds'), ?, ?, ?)
                """,
                (norm, user_id, purpose, code_hash, ttl_seconds, max_attempts, ip, user_agent),
            )
    conn.commit()


def count_email_requests(conn: sqlite3.Connection, *, email: str, hours: int) -> int:
    norm = _normalize_email(email)
    return int(
        conn.execute(
            """
            SELECT COUNT(1)
            FROM auth_email_codes
            WHERE email=? AND created_at > datetime('now', ?||' hours')
            """,
            (norm, -abs(hours)),
        ).fetchone()[0]
    )


def count_ip_requests(conn: sqlite3.Connection, *, ip: str | None, hours: int) -> int:
    if not ip:
        return 0
    return int(
        conn.execute(
            """
            SELECT COUNT(1)
            FROM auth_email_codes
            WHERE created_ip=? AND created_at > datetime('now', ?||' hours')
            """,
            (ip, -abs(hours)),
        ).fetchone()[0]
    )


def verify_email_code(
    conn: sqlite3.Connection,
    *,
    email: str,
    purpose: str,
    input_hash: str,
) -> tuple[bool, Optional[int]]:
    norm = _normalize_email(email)
    row = conn.execute(
        """
        SELECT * FROM auth_email_codes
        WHERE email=? AND purpose=? AND consumed_at IS NULL
        ORDER BY id DESC
        LIMIT 1
        """,
        (norm, purpose),
    ).fetchone()
    if not row:
        return False, None
    # Check expiry (if expired, consider invalid)
    exp = row["expires_at"]
    expired = conn.execute("SELECT CASE WHEN ? <= CURRENT_TIMESTAMP THEN 1 ELSE 0 END", (str(exp),)).fetchone()[0]
    if int(expired):
        return False, None
    if row["code_hash"] != input_hash:
        attempts = int(row["attempt_count"] or 0) + 1
        conn.execute("UPDATE auth_email_codes SET attempt_count=? WHERE id=?", (attempts, int(row["id"])))
        try:
            max_attempts = int(row["max_attempts"] or 5)
        except (TypeError, ValueError):
            max_attempts = 5
        if attempts >= max_attempts:
            conn.execute("UPDATE auth_email_codes SET consumed_at=CURRENT_TIMESTAMP WHERE id=?", (int(row["id"]),))
        conn.commit()
        return False, None
    # Success: consume this and invalidate others of same (email,purpose)
    conn.execute("UPDATE auth_email_codes SET consumed_at=CURRENT_TIMESTAMP WHERE id=?", (int(row["id"]),))
    conn.execute(
        "UPDATE auth_email_codes SET consumed_at=CURRENT_TIMESTAMP WHERE email=? AND purpose=? AND consumed_at IS NULL AND id<>?",
        (norm, purpose, int(row["id"]))
    )
    conn.commit()
    uid = row["user_id"]
    return True, (int(uid) if uid is not None else None)


def delete_pipeline(conn: sqlite3.Connection, pid: int) -> None:
    cur = conn.cursor()
    for t in (
        "pipeline_filters",
        "pipeline_writers",
        "pipeline_writer_metric_weights",
        "pipeline_deliveries_email",
        "pipeline_deliveries_feishu",
        "pipeline_runs",
    ):
        cur.execute(f"DELETE FROM {t} WHERE pipeline_id=?", (pid,))
    cur.execute("DELETE FROM pipelines WHERE id=?", (pid,))
    conn.commit()


def fetch_options(conn: sqlite3.Connection, user: Optional[dict] = None) -> dict:
    rules, whitelist_map, _ = _load_visibility_maps(conn)
    preloaded = (rules, whitelist_map, _)
    try:
        is_admin = int(user.get("is_admin", 0)) == 1 if user else False
    except Exception:
        is_admin = False
    try:
        user_id = int(user.get("id")) if user and user.get("id") is not None else None
    except Exception:
        user_id = None

    def _can(resource_type: str, key: str) -> tuple[bool, Optional[str]]:
        return can_access_resource(conn, resource_type, key, user, preloaded=preloaded)

    cur = conn.cursor()
    rows = cur.execute(
        "SELECT DISTINCT category FROM info WHERE category IS NOT NULL AND TRIM(category) <> '' ORDER BY category"
    ).fetchall()
    categories = [r[0] for r in rows]
    # Pipeline classes are optional; ignore if table missing
    pipeline_classes: list[dict] = []
    try:
        class_rows = cur.execute(
            """
            SELECT id, key, label_zh, description, enabled
            FROM pipeline_classes
            ORDER BY id
            """
        ).fetchall()
        cat_rows = cur.execute(
            "SELECT pipeline_class_id, category_key FROM pipeline_class_categories"
        ).fetchall()
        eval_rows = cur.execute(
            "SELECT pipeline_class_id, evaluator_key FROM pipeline_class_evaluators"
        ).fetchall()
        writer_rows = cur.execute(
            "SELECT pipeline_class_id, writer_type FROM pipeline_class_writers"
        ).fetchall()
        cat_map: dict[int, list[str]] = {}
        eval_map: dict[int, list[str]] = {}
        writer_map: dict[int, list[str]] = {}
        for row in cat_rows:
            cid = int(row[0])
            cat_map.setdefault(cid, []).append(str(row[1]))
        for row in eval_rows:
            cid = int(row[0])
            eval_map.setdefault(cid, []).append(str(row[1]))
        for row in writer_rows:
            cid = int(row[0])
            writer_map.setdefault(cid, []).append(str(row[1]))
        for r in class_rows:
            cid = int(r["id"])
            key = str(r["key"])
            rule = rules.get(("pipeline_class", key))
            can_view, reason = _can("pipeline_class", key)
            if not can_view:
                continue
            writers_allowed = _dedupe_str_list(writer_map.get(cid, []))
            if not is_admin:
                writers_allowed = [w for w in writers_allowed if _can("writer_type", w)[0]]
            pipeline_classes.append(
                {
                    "id": cid,
                    "key": key,
                    "label_zh": r["label_zh"],
                    "description": r["description"],
                    "enabled": int(r["enabled"] or 0),
                    "categories": _dedupe_str_list(cat_map.get(cid, [])),
                    "evaluators": _dedupe_str_list(eval_map.get(cid, [])),
                    "writers": writers_allowed,
                    "visibility": (rule.get("visibility") if rule else "public") or "public",
                    "whitelist_user_ids": sorted(whitelist_map.get(rule["id"], set())) if rule else [],
                    "whitelist_count": len(whitelist_map.get(rule["id"], set())) if rule else 0,
                    "visibility_reason": reason or "public",
                }
            )
    except sqlite3.OperationalError:
        pipeline_classes = []
    evaluators = fetch_evaluators(conn, user=user)
    writer_types = [w for w in _known_writer_types(conn) if is_admin or _can("writer_type", w)[0]]
    return {
        "categories": categories,
        "pipeline_classes": pipeline_classes,
        "writer_types": writer_types,
        "delivery_kinds": ["email", "feishu"],
        "metrics": _list_active_metrics(conn),
        "evaluators": evaluators,
    }


def _dedupe_str_list(values: Iterable[object]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for v in values:
        key = str(v or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(key)
    return result


def fetch_pipeline_classes(
    conn: sqlite3.Connection,
    *,
    include_whitelist: bool = False,
    user: Optional[dict] = None,
) -> list[dict]:
    rules, whitelist_map, whitelist_detail = _load_visibility_maps(conn)
    preloaded = (rules, whitelist_map, whitelist_detail)
    try:
        is_admin = int(user.get("is_admin", 0)) == 1 if user else False
    except Exception:
        is_admin = False
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT id, key, label_zh, description, enabled, created_at, updated_at FROM pipeline_classes ORDER BY id"
    ).fetchall()
    cat_rows = cur.execute(
        "SELECT pipeline_class_id, category_key FROM pipeline_class_categories"
    ).fetchall()
    eval_rows = cur.execute(
        "SELECT pipeline_class_id, evaluator_key FROM pipeline_class_evaluators"
    ).fetchall()
    writer_rows = cur.execute(
        "SELECT pipeline_class_id, writer_type FROM pipeline_class_writers"
    ).fetchall()
    cat_map: dict[int, list[str]] = {}
    eval_map: dict[int, list[str]] = {}
    writer_map: dict[int, list[str]] = {}
    for row in cat_rows:
        cid = int(row[0])
        cat_map.setdefault(cid, []).append(str(row[1]))
    for row in eval_rows:
        cid = int(row[0])
        eval_map.setdefault(cid, []).append(str(row[1]))
    for row in writer_rows:
        cid = int(row[0])
        writer_map.setdefault(cid, []).append(str(row[1]))
    result: list[dict] = []
    for r in rows:
        cid = int(r["id"])
        key = str(r["key"])
        rule = rules.get(("pipeline_class", key))
        can_view, reason = can_access_resource(conn, "pipeline_class", key, user, preloaded=preloaded)
        if not can_view and not is_admin:
            continue
        writers_allowed = _dedupe_str_list(writer_map.get(cid, []))
        if not is_admin:
            writers_allowed = [
                w for w in writers_allowed if can_access_resource(conn, "writer_type", w, user, preloaded=preloaded)[0]
            ]
        result.append(
            {
                "id": cid,
                "key": key,
                "label_zh": r["label_zh"],
                "description": r["description"],
                "enabled": int(r["enabled"] or 0),
                "categories": _dedupe_str_list(cat_map.get(cid, [])),
                "evaluators": _dedupe_str_list(eval_map.get(cid, [])),
                "writers": writers_allowed,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "visibility": (rule.get("visibility") if rule else "public") or "public",
                "whitelist_user_ids": (
                    sorted(whitelist_map.get(rule["id"], set())) if (include_whitelist and rule) else None
                ),
                "whitelist_users": (
                    whitelist_detail.get(rule["id"], []) if (include_whitelist and rule) else None
                ),
                "whitelist_count": len(whitelist_map.get(rule["id"], set())) if rule else 0,
                "visibility_reason": reason or ("admin" if is_admin else "public"),
            }
        )
    return result


def _replace_pipeline_class_links(
    conn: sqlite3.Connection,
    cid: int,
    *,
    categories: Optional[Iterable[str]] = None,
    evaluators: Optional[Iterable[str]] = None,
    writers: Optional[Iterable[str]] = None,
) -> None:
    cur = conn.cursor()
    if categories is not None and categories is not _MISSING:
        allowed_categories = {row[0] for row in cur.execute("SELECT key FROM categories").fetchall()}
        cur.execute("DELETE FROM pipeline_class_categories WHERE pipeline_class_id=?", (cid,))
        rows_to_insert = []
        for cat in _dedupe_str_list(categories):
            if cat not in allowed_categories:
                raise ValueError(f"未找到分类：{cat}")
            rows_to_insert.append((cid, cat))
        if rows_to_insert:
            cur.executemany(
                "INSERT OR REPLACE INTO pipeline_class_categories (pipeline_class_id, category_key) VALUES (?, ?)",
                rows_to_insert,
            )
    if evaluators is not None and evaluators is not _MISSING:
        cur.execute("DELETE FROM pipeline_class_evaluators WHERE pipeline_class_id=?", (cid,))
        rows_to_insert = [(cid, ev) for ev in _dedupe_str_list(evaluators)]
        if rows_to_insert:
            cur.executemany(
                "INSERT OR REPLACE INTO pipeline_class_evaluators (pipeline_class_id, evaluator_key) VALUES (?, ?)",
                rows_to_insert,
            )
    if writers is not None and writers is not _MISSING:
        cur.execute("DELETE FROM pipeline_class_writers WHERE pipeline_class_id=?", (cid,))
        rows_to_insert = [(cid, wt) for wt in _dedupe_str_list(writers)]
        if rows_to_insert:
            cur.executemany(
                "INSERT OR REPLACE INTO pipeline_class_writers (pipeline_class_id, writer_type) VALUES (?, ?)",
                rows_to_insert,
            )


def create_pipeline_class(conn: sqlite3.Connection, payload: dict, *, actor_user_id: Optional[int] = None) -> int:
    cur = conn.cursor()
    key = str(payload.get("key") or "").strip()
    label = str(payload.get("label_zh") or "").strip()
    description = payload.get("description")
    enabled_raw = payload.get("enabled", 1)
    visibility_raw = payload.get("visibility", "public")
    whitelist_ids_raw = payload.get("whitelist_user_ids")
    try:
        enabled = 1 if int(enabled_raw) else 0
    except (TypeError, ValueError):
        enabled = 1
    if not key:
        raise ValueError("缺少管线类别 key")
    if not label:
        raise ValueError("缺少管线类别名称")
    cur.execute(
        "INSERT INTO pipeline_classes (key, label_zh, description, enabled) VALUES (?, ?, ?, ?)",
        (key, label, description, enabled),
    )
    cid = int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])
    _replace_pipeline_class_links(
        conn,
        cid,
        categories=payload.get("categories"),
        evaluators=payload.get("evaluators"),
        writers=payload.get("writers"),
    )
    _ensure_visibility_rule(
        conn,
        "pipeline_class",
        key,
        visibility=_normalize_visibility_value(visibility_raw),
        whitelist_user_ids=whitelist_ids_raw if whitelist_ids_raw is not None else None,
        actor_user_id=actor_user_id,
    )
    conn.commit()
    return cid


def update_pipeline_class(conn: sqlite3.Connection, cid: int, payload: dict, *, actor_user_id: Optional[int] = None) -> None:
    cur = conn.cursor()
    exists = cur.execute("SELECT id, key FROM pipeline_classes WHERE id=?", (cid,)).fetchone()
    if not exists:
        raise ValueError("未找到管线类别")
    existing_key = str(exists["key"])
    raw_key = payload.get("key", _MISSING)
    raw_label = payload.get("label_zh", _MISSING)
    raw_desc = payload.get("description", _MISSING)
    raw_enabled = payload.get("enabled", _MISSING)
    raw_visibility = payload.get("visibility", _MISSING)
    raw_whitelist = payload.get("whitelist_user_ids", _MISSING)
    try:
        enabled_param = None if raw_enabled is _MISSING else (1 if int(raw_enabled) else 0)
    except (TypeError, ValueError):
        enabled_param = 1
    new_key = existing_key if raw_key is _MISSING else str(raw_key or "").strip()
    cur.execute(
        """
        UPDATE pipeline_classes
        SET key=COALESCE(?, key),
            label_zh=COALESCE(?, label_zh),
            description=COALESCE(?, description),
            enabled=COALESCE(?, enabled),
            updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (
            None if raw_key is _MISSING else new_key,
            None if raw_label is _MISSING else str(raw_label or "").strip(),
            None if raw_desc is _MISSING else raw_desc,
            enabled_param,
            cid,
        ),
    )
    _replace_pipeline_class_links(
        conn,
        cid,
        categories=payload.get("categories", _MISSING) if "categories" in payload else _MISSING,
        evaluators=payload.get("evaluators", _MISSING) if "evaluators" in payload else _MISSING,
        writers=payload.get("writers", _MISSING) if "writers" in payload else _MISSING,
    )
    if raw_visibility is not _MISSING or raw_whitelist is not _MISSING or new_key:
        set_visibility_rule(
            conn,
            "pipeline_class",
            new_key,
            visibility=raw_visibility,
            whitelist_user_ids=raw_whitelist,
            actor_user_id=actor_user_id,
        )
    else:
        _ensure_visibility_rule(conn, "pipeline_class", new_key, actor_user_id=actor_user_id)
    conn.commit()


def delete_pipeline_class(conn: sqlite3.Connection, cid: int) -> None:
    cur = conn.cursor()
    row = cur.execute("SELECT id, key FROM pipeline_classes WHERE id=?", (cid,)).fetchone()
    if not row:
        raise ValueError("未找到管线类别")
    class_key = str(row["key"])
    dependent = cur.execute("SELECT COUNT(1) FROM pipelines WHERE pipeline_class_id=?", (cid,)).fetchone()
    if dependent and int(dependent[0]) > 0:
        raise ValueError("存在关联管线，无法删除")
    for table in ("pipeline_class_categories", "pipeline_class_evaluators", "pipeline_class_writers"):
        cur.execute(f"DELETE FROM {table} WHERE pipeline_class_id=?", (cid,))
    cur.execute("DELETE FROM pipeline_classes WHERE id=?", (cid,))
    try:
        cur.execute(
            "DELETE FROM resource_visibility_rules WHERE resource_type='pipeline_class' AND resource_key=?",
            (class_key,),
        )
    except Exception:
        pass
    conn.commit()


def fetch_categories(conn: sqlite3.Connection) -> list[dict]:
    try:
        rows = conn.execute(
            """
            SELECT id, key, label_zh, enabled, allow_parallel, created_at, updated_at
            FROM categories
            ORDER BY id
            """
        ).fetchall()
        has_parallel = True
    except sqlite3.OperationalError:
        rows = conn.execute(
            """
            SELECT id, key, label_zh, enabled, created_at, updated_at
            FROM categories
            ORDER BY id
            """
        ).fetchall()
        has_parallel = False
    return [
        {
            "id": int(row["id"]),
            "key": row["key"],
            "label_zh": row["label_zh"],
            "enabled": int(row["enabled"]),
            "allow_parallel": int(row["allow_parallel"]) if has_parallel and row["allow_parallel"] is not None else 1,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def fetch_category(conn: sqlite3.Connection, cid: int) -> Optional[dict]:
    try:
        row = conn.execute(
            """
            SELECT id, key, label_zh, enabled, allow_parallel, created_at, updated_at
            FROM categories
            WHERE id=?
            """,
            (cid,),
        ).fetchone()
        has_parallel = True
    except sqlite3.OperationalError:
        row = conn.execute(
            """
            SELECT id, key, label_zh, enabled, created_at, updated_at
            FROM categories
            WHERE id=?
            """,
            (cid,),
        ).fetchone()
        has_parallel = False
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "key": row["key"],
        "label_zh": row["label_zh"],
        "enabled": int(row["enabled"]),
        "allow_parallel": int(row["allow_parallel"]) if has_parallel and row["allow_parallel"] is not None else 1,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create_category(conn: sqlite3.Connection, payload: dict) -> int:
    cur = conn.cursor()
    key = str(payload.get("key") or "").strip()
    label = str(payload.get("label_zh") or "").strip()
    enabled = 1 if int(payload.get("enabled", 1) or 0) else 0
    allow_parallel = 1 if int(payload.get("allow_parallel", 1) or 0) else 0
    if not key:
        raise ValueError("类别 key 不能为空")
    if not label:
        raise ValueError("类别名称不能为空")
    cur.execute(
        "INSERT INTO categories (key, label_zh, enabled, allow_parallel) VALUES (?, ?, ?, ?)",
        (key, label, enabled, allow_parallel),
    )
    conn.commit()
    return int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])


def update_category(conn: sqlite3.Connection, cid: int, payload: dict) -> None:
    cur = conn.cursor()
    existing = fetch_category(conn, cid)
    if not existing:
        raise ValueError("未找到类别")
    new_key = str(payload.get("key") or "").strip() or existing["key"]
    new_label = str(payload.get("label_zh") or existing["label_zh"]).strip()
    if not new_label:
        raise ValueError("类别名称不能为空")
    new_enabled = 1 if int(payload.get("enabled", existing["enabled"]) or 0) else 0
    new_allow_parallel = 1 if int(payload.get("allow_parallel", existing.get("allow_parallel", 1)) or 0) else 0
    if new_key != existing["key"]:
        ref_count = cur.execute(
            "SELECT COUNT(1) FROM sources WHERE category_key=?",
            (existing["key"],),
        ).fetchone()[0]
        if ref_count:
            raise ValueError("该类别仍有关联来源，无法修改 key")
    cur.execute(
        """
        UPDATE categories
        SET key=?, label_zh=?, enabled=?, allow_parallel=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (new_key, new_label, new_enabled, new_allow_parallel, cid),
    )
    conn.commit()


def delete_category(conn: sqlite3.Connection, cid: int) -> None:
    cur = conn.cursor()
    existing = fetch_category(conn, cid)
    if not existing:
        raise ValueError("未找到类别")
    key = existing["key"]
    ref_sources = cur.execute(
        "SELECT COUNT(1) FROM sources WHERE category_key=?",
        (key,),
    ).fetchone()[0]
    if ref_sources:
        raise ValueError("该类别仍有关联来源，无法删除")
    ref_info = cur.execute(
        "SELECT COUNT(1) FROM info WHERE category=?",
        (key,),
    ).fetchone()[0]
    if ref_info:
        raise ValueError("该类别仍有关联资讯，无法删除")
    cur.execute("DELETE FROM categories WHERE id=?", (cid,))
    conn.commit()


def fetch_sources(conn: sqlite3.Connection) -> list[dict]:
    addresses_map = _fetch_source_addresses_map(conn)
    rows = conn.execute(
        """
        SELECT s.id, s.key, s.label_zh, s.enabled, s.category_key,
               s.script_path, s.created_at, s.updated_at,
               c.label_zh AS category_label
        FROM sources AS s
        LEFT JOIN categories AS c ON c.key = s.category_key
        ORDER BY s.id
        """
    ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "key": row["key"],
            "label_zh": row["label_zh"],
            "enabled": int(row["enabled"]),
            "category_key": row["category_key"],
            "script_path": row["script_path"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "category_label": row["category_label"],
            "addresses": addresses_map.get(int(row["id"]), []),
        }
        for row in rows
    ]


def fetch_source(conn: sqlite3.Connection, sid: int) -> Optional[dict]:
    row = conn.execute(
        """
        SELECT id, key, label_zh, enabled, category_key, script_path,
               created_at, updated_at
        FROM sources
        WHERE id=?
        """,
        (sid,),
    ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "key": row["key"],
        "label_zh": row["label_zh"],
        "enabled": int(row["enabled"]),
        "category_key": row["category_key"],
        "script_path": row["script_path"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "addresses": fetch_source_addresses(conn, sid),
    }


def _ensure_category_exists(conn: sqlite3.Connection, category_key: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM categories WHERE key=?",
        (category_key,),
    ).fetchone()
    if not row:
        raise ValueError("关联的类别不存在")


def _normalize_addresses(addresses: Any) -> List[str]:
    if addresses is None:
        return []
    if isinstance(addresses, (str, bytes, bytearray)):
        raw_items: List[Any] = [addresses]
    elif isinstance(addresses, Iterable):
        raw_items = list(addresses)
    else:
        raw_items = [addresses]

    normalized: List[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        if isinstance(raw, (bytes, bytearray)):
            text = raw.decode("utf-8", errors="ignore")
        else:
            text = str(raw)
        text = text.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        normalized.append(text)
    return normalized


def _replace_source_addresses(
    conn: sqlite3.Connection,
    source_id: int,
    addresses: List[str],
) -> None:
    cur = conn.cursor()
    cur.execute("DELETE FROM source_address WHERE source_id=?", (source_id,))
    if addresses:
        cur.executemany(
            "INSERT INTO source_address (source_id, address) VALUES (?, ?)",
            [(source_id, addr) for addr in addresses],
        )


def fetch_source_addresses(conn: sqlite3.Connection, source_id: int) -> List[str]:
    rows = conn.execute(
        """
        SELECT address
        FROM source_address
        WHERE source_id=?
        ORDER BY id
        """,
        (source_id,),
    ).fetchall()
    return [row["address"] for row in rows]


def _fetch_source_addresses_map(conn: sqlite3.Connection) -> Dict[int, List[str]]:
    rows = conn.execute(
        "SELECT source_id, address FROM source_address ORDER BY id"
    ).fetchall()
    mapping: Dict[int, List[str]] = {}
    for row in rows:
        sid = int(row["source_id"])
        mapping.setdefault(sid, []).append(row["address"])
    return mapping


def create_source(conn: sqlite3.Connection, payload: dict) -> int:
    cur = conn.cursor()
    key = str(payload.get("key") or "").strip()
    label = str(payload.get("label_zh") or "").strip()
    category_key = str(payload.get("category_key") or "").strip()
    script_path = str(payload.get("script_path") or "").strip()
    enabled = 1 if int(payload.get("enabled", 1) or 0) else 0
    addresses = _normalize_addresses(payload.get("addresses"))
    if not key:
        raise ValueError("来源 key 不能为空")
    if not label:
        raise ValueError("来源名称不能为空")
    if not category_key:
        raise ValueError("来源所属类别不能为空")
    if not script_path:
        raise ValueError("脚本路径不能为空")
    _ensure_category_exists(conn, category_key)
    cur.execute(
        """
        INSERT INTO sources (key, label_zh, enabled, category_key, script_path)
        VALUES (?, ?, ?, ?, ?)
        """,
        (key, label, enabled, category_key, script_path),
    )
    new_id = int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])
    _replace_source_addresses(conn, new_id, addresses)
    conn.commit()
    return new_id


def update_source(conn: sqlite3.Connection, sid: int, payload: dict) -> None:
    cur = conn.cursor()
    existing = fetch_source(conn, sid)
    if not existing:
        raise ValueError("未找到来源")
    new_key = str(payload.get("key") or "").strip() or existing["key"]
    new_label = str(payload.get("label_zh") or existing["label_zh"]).strip()
    if not new_label:
        raise ValueError("来源名称不能为空")
    new_category_key = str(payload.get("category_key") or existing["category_key"]).strip()
    if not new_category_key:
        raise ValueError("来源所属类别不能为空")
    new_script_path = str(payload.get("script_path") or existing["script_path"]).strip()
    if not new_script_path:
        raise ValueError("脚本路径不能为空")
    new_enabled = 1 if int(payload.get("enabled", existing["enabled"]) or 0) else 0
    _ensure_category_exists(conn, new_category_key)
    cur.execute(
        """
        UPDATE sources
        SET key=?, label_zh=?, enabled=?, category_key=?, script_path=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (new_key, new_label, new_enabled, new_category_key, new_script_path, sid),
    )
    if new_key != existing["key"]:
        cur.execute(
            "UPDATE info SET source=? WHERE source=?",
            (new_key, existing["key"]),
        )
    if new_category_key != existing["category_key"]:
        cur.execute(
            "UPDATE info SET category=? WHERE category=?",
            (new_category_key, existing["category_key"]),
        )
    addresses_data = payload.get("addresses", _MISSING)
    if addresses_data is not _MISSING:
        new_addresses = _normalize_addresses(addresses_data)
        _replace_source_addresses(conn, sid, new_addresses)
    conn.commit()


def delete_source(conn: sqlite3.Connection, sid: int) -> None:
    cur = conn.cursor()
    existing = fetch_source(conn, sid)
    if not existing:
        raise ValueError("未找到来源")
    cur.execute("DELETE FROM source_address WHERE source_id=?", (sid,))
    cur.execute("DELETE FROM sources WHERE id=?", (sid,))
    conn.commit()


def fetch_info_list(
    conn: sqlite3.Connection,
    *,
    limit: int,
    offset: int,
    category: Optional[str] = None,
    source: Optional[str] = None,
    search: Optional[str] = None,
    search_fields: Optional[List[str]] = None,
    evaluator_key: Optional[str] = None,
) -> dict:
    clauses: List[str] = []
    params: List[Any] = []
    eval_key = (evaluator_key or DEFAULT_EVALUATOR_KEY).strip() or DEFAULT_EVALUATOR_KEY
    agg_params: List[Any] = []
    agg_where = ""
    if evaluator_key:
        agg_where = "WHERE evaluator_key=?"
        agg_params.append(eval_key)
    if category:
        cat_key = category.strip()
        if cat_key:
            clauses.append("i.category = ?")
            params.append(cat_key)
    if source:
        src_key = source.strip()
        if src_key:
            clauses.append("i.source = ?")
            params.append(src_key)
    term = search.strip() if isinstance(search, str) else ""
    normalized_fields: List[str] = []
    for field in search_fields or []:
        key = str(field or "").strip().lower()
        if key and key in INFO_SEARCH_FIELD_MAP and key not in normalized_fields:
            normalized_fields.append(key)
    if term:
        fields = normalized_fields or list(DEFAULT_INFO_SEARCH_FIELDS)
        like = f"%{term}%"
        search_predicates: List[str] = []
        search_params: List[Any] = []
        for field in fields:
            col = INFO_SEARCH_FIELD_MAP[field]
            if col.startswith("r."):
                col_expr = col.replace("r.", "rs.")
                search_predicates.append(
                    f"EXISTS (SELECT 1 FROM info_ai_review AS rs WHERE rs.info_id = i.id AND {col_expr} LIKE ?)"
                )
            else:
                search_predicates.append(f"{col} LIKE ?")
            search_params.append(like)
        if search_predicates:
            clauses.append("(" + " OR ".join(search_predicates) + ")")
            params.extend(search_params)
    where_clause = "WHERE " + " AND ".join(clauses) if clauses else ""
    review_agg_join = f"""
        LEFT JOIN (
            SELECT info_id,
                   AVG(final_score) AS final_score_avg,
                   COUNT(*) AS review_count,
                   MAX(updated_at) AS last_review_at
            FROM info_ai_review
            {agg_where}
            GROUP BY info_id
        ) AS r ON r.info_id = i.id
    """
    total = conn.execute(
        f"SELECT COUNT(DISTINCT i.id) FROM info AS i {review_agg_join} {where_clause}",
        [*agg_params, *params],
    ).fetchone()[0]
    # For data rows, reuse the same join (already scoped if evaluator is provided).
    data_params: List[Any] = [*agg_params, *params, limit, offset]
    rows = conn.execute(
        f"""
        SELECT i.id,
               i.title,
               i.source,
               COALESCE(src.label_zh, i.source) AS source_label,
               i.category,
               COALESCE(cat.label_zh, i.category) AS category_label,
               i.publish,
               i.link,
               i.store_link,
               r.final_score_avg,
               r.review_count,
               r.last_review_at AS review_updated_at
        FROM info AS i
        LEFT JOIN sources AS src ON src.key = i.source
        LEFT JOIN categories AS cat ON cat.key = i.category
        {review_agg_join}
        {where_clause}
        ORDER BY i.publish DESC, i.id DESC
        LIMIT ? OFFSET ?
        """,
        data_params,
    ).fetchall()
    items = [
        {
            "id": int(row["id"]),
            "title": row["title"],
            "source": row["source"],
            "source_label": row["source_label"],
            "category": row["category"],
            "category_label": row["category_label"],
            "publish": row["publish"],
            "link": row["link"],
            "store_link": row["store_link"],
            "final_score": float(row["final_score_avg"]) if row["final_score_avg"] is not None else None,
            "review_count": int(row["review_count"]) if row["review_count"] is not None else 0,
            "review_updated_at": row["review_updated_at"],
        }
        for row in rows
    ]
    return {"items": items, "total": int(total)}


def fetch_info_detail(conn: sqlite3.Connection, info_id: int) -> Optional[dict]:
    row = conn.execute(
        """
        SELECT i.id, i.title, i.source, i.category, i.publish, i.link, i.store_link, i.creator, i.detail,
               COALESCE(src.label_zh, i.source) AS source_label,
               COALESCE(cat.label_zh, i.category) AS category_label
        FROM info AS i
        LEFT JOIN sources AS src ON src.key = i.source
        LEFT JOIN categories AS cat ON cat.key = i.category
        WHERE i.id = ?
        """,
        (info_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "source": row["source"],
        "source_label": row["source_label"],
        "category": row["category"],
        "category_label": row["category_label"],
        "publish": row["publish"],
        "link": row["link"],
        "store_link": row["store_link"],
        "creator": row["creator"],
        "detail": row["detail"],
    }


def fetch_info_ai_review(conn: sqlite3.Connection, info_id: int, evaluator_key: Optional[str] = None) -> dict:
    eval_key = (evaluator_key or DEFAULT_EVALUATOR_KEY).strip() or DEFAULT_EVALUATOR_KEY
    review_has_eval = _has_column(conn, "info_ai_review", "evaluator_key")
    scores_has_eval = _has_column(conn, "info_ai_scores", "evaluator_key")
    review_params: list[Any] = [info_id]
    review_sql = """
        SELECT final_score,
               ai_comment,
               ai_summary,
               ai_key_concepts,
               ai_summary_long,
               raw_response,
               updated_at,
               created_at,
               evaluator_key
        FROM info_ai_review
        WHERE info_id=?
    """
    if review_has_eval:
        review_sql += " AND evaluator_key=?"
        review_params.append(eval_key)
    review = conn.execute(review_sql, tuple(review_params)).fetchone()
    scores_params: list[Any] = [info_id]
    scores_sql = """
        SELECT m.key, m.label_zh, s.score
        FROM info_ai_scores AS s
        JOIN ai_metrics AS m ON m.id = s.metric_id
        WHERE s.info_id=?
    """
    if scores_has_eval:
        scores_sql += " AND s.evaluator_key=?"
        scores_params.append(eval_key)
    scores_sql += " ORDER BY m.sort_order ASC, m.id ASC"
    scores = conn.execute(scores_sql, tuple(scores_params)).fetchall()
    concepts: list[str] = []
    if review:
        raw_concepts = review["ai_key_concepts"]
        if isinstance(raw_concepts, (bytes, bytearray)):
            raw_concepts = raw_concepts.decode("utf-8", errors="ignore")
        if raw_concepts:
            if isinstance(raw_concepts, str):
                text = raw_concepts.strip()
            else:
                text = str(raw_concepts)
            if text:
                try:
                    parsed = json.loads(text)
                except (json.JSONDecodeError, TypeError):
                    normalized = text.replace("，", ",").replace("、", ",").replace(";", ",")
                    concepts = [item.strip() for item in normalized.split(",") if item.strip()]
                else:
                    if isinstance(parsed, list):
                        concepts = [str(item).strip() for item in parsed if str(item).strip()]
                    elif isinstance(parsed, str):
                        normalized = parsed.replace("，", ",").replace("、", ",").replace(";", ",")
                        concepts = [item.strip() for item in normalized.split(",") if item.strip()]
                    else:
                        concepts = []

    available_keys: set[str] = set()
    if review_has_eval:
        try:
            for row in conn.execute(
                "SELECT DISTINCT evaluator_key FROM info_ai_review WHERE info_id=?",
                (info_id,),
            ).fetchall():
                if row and row[0]:
                    available_keys.add(str(row[0]))
        except sqlite3.OperationalError:
            pass
    if scores_has_eval:
        try:
            for row in conn.execute(
                "SELECT DISTINCT evaluator_key FROM info_ai_scores WHERE info_id=?",
                (info_id,),
            ).fetchall():
                if row and row[0]:
                    available_keys.add(str(row[0]))
        except sqlite3.OperationalError:
            pass
    if not review_has_eval and not scores_has_eval:
        available_keys.add(DEFAULT_EVALUATOR_KEY)
    labels: dict[str, str] = {}
    try:
        eval_rows = conn.execute("SELECT key, label_zh FROM evaluators").fetchall()
        labels = {str(r[0]): str(r[1]) for r in eval_rows}
    except sqlite3.OperationalError:
        labels = {}
    available_list = [
        {"key": key, "label_zh": labels.get(key), "active": int(key == eval_key)}
        for key in sorted(available_keys)
    ]

    result = {
        "final_score": float(review["final_score"]) if review and review["final_score"] is not None else None,
        "ai_comment": review["ai_comment"] if review else None,
        "ai_summary": review["ai_summary"] if review else None,
        "ai_key_concepts": concepts,
        "ai_summary_long": review["ai_summary_long"] if review else None,
        "raw_response": review["raw_response"] if review else None,
        "updated_at": review["updated_at"] if review else None,
        "created_at": review["created_at"] if review else None,
        "evaluator_key": eval_key,
        "available_evaluators": available_list,
        "scores": [
            {
                "metric_key": row["key"],
                "metric_label": row["label_zh"],
                "score": int(row["score"]),
            }
            for row in scores
        ],
    }
    result["has_review"] = bool(result["scores"]) or result["final_score"] is not None
    return result


def fetch_ai_metrics(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, key, label_zh, rate_guide_zh, default_weight, active, sort_order, created_at, updated_at
        FROM ai_metrics
        ORDER BY sort_order ASC, id ASC
        """
    ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "key": row["key"],
            "label_zh": row["label_zh"],
            "rate_guide_zh": row["rate_guide_zh"],
            "default_weight": float(row["default_weight"]) if row["default_weight"] is not None else None,
            "active": int(row["active"]),
            "sort_order": int(row["sort_order"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def create_ai_metric(conn: sqlite3.Connection, payload: dict) -> int:
    cur = conn.cursor()
    key = str(payload.get("key") or "").strip()
    label = str(payload.get("label_zh") or "").strip()
    rate_guide = payload.get("rate_guide_zh")
    default_weight = payload.get("default_weight")
    sort_order = payload.get("sort_order", 0)
    active = 1 if int(payload.get("active", 1) or 0) else 0
    if not key:
        raise ValueError("指标 key 不能为空")
    if not label:
        raise ValueError("指标名称不能为空")
    weight_value = None
    if default_weight is not None and str(default_weight).strip() != "":
        try:
            weight_value = float(default_weight)
        except (TypeError, ValueError):
            raise ValueError("默认权重需要是数值")
    try:
        sort_value = int(sort_order)
    except (TypeError, ValueError):
        sort_value = 0
    cur.execute(
        """
        INSERT INTO ai_metrics (key, label_zh, rate_guide_zh, default_weight, active, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (key, label, rate_guide, weight_value, active, sort_value),
    )
    conn.commit()
    return int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])


def update_ai_metric(conn: sqlite3.Connection, metric_id: int, payload: dict) -> None:
    cur = conn.cursor()
    existing = cur.execute(
        "SELECT id, key FROM ai_metrics WHERE id=?",
        (metric_id,),
    ).fetchone()
    if not existing:
        raise ValueError("未找到指标")
    label = payload.get("label_zh")
    rate_guide = payload.get("rate_guide_zh")
    default_weight = payload.get("default_weight")
    sort_order = payload.get("sort_order")
    active = payload.get("active")
    updates: List[str] = []
    params: List[Any] = []
    if label is not None:
        name = str(label).strip()
        if not name:
            raise ValueError("指标名称不能为空")
        updates.append("label_zh=?")
        params.append(name)
    if rate_guide is not None:
        updates.append("rate_guide_zh=?")
        params.append(rate_guide)
    if default_weight is not None:
        if str(default_weight).strip() == "":
            updates.append("default_weight=?")
            params.append(None)
        else:
            try:
                weight_value = float(default_weight)
            except (TypeError, ValueError):
                raise ValueError("默认权重需要是数值")
            updates.append("default_weight=?")
            params.append(weight_value)
    if sort_order is not None:
        try:
            sort_value = int(sort_order)
        except (TypeError, ValueError):
            raise ValueError("排序需要是整数")
        updates.append("sort_order=?")
        params.append(sort_value)
    if active is not None:
        active_flag = 1 if int(active or 0) else 0
        updates.append("active=?")
        params.append(active_flag)
    if not updates:
        return
    updates.append("updated_at=CURRENT_TIMESTAMP")
    cur.execute(
        f"UPDATE ai_metrics SET {', '.join(updates)} WHERE id=?",
        [*params, metric_id],
    )
    conn.commit()


def delete_ai_metric(conn: sqlite3.Connection, metric_id: int) -> None:
    cur = conn.cursor()
    existing = cur.execute("SELECT id FROM ai_metrics WHERE id=?", (metric_id,)).fetchone()
    if not existing:
        raise ValueError("未找到指标")
    refs_scores = cur.execute(
        "SELECT COUNT(1) FROM info_ai_scores WHERE metric_id=?",
        (metric_id,),
    ).fetchone()[0]
    if refs_scores:
        raise ValueError("仍有关联的资讯评分记录，无法删除")
    refs_weights = cur.execute(
        "SELECT COUNT(1) FROM pipeline_writer_metric_weights WHERE metric_id=?",
        (metric_id,),
    ).fetchone()[0]
    if refs_weights:
        raise ValueError("仍有关联的投递配置指标，无法删除")
    cur.execute("DELETE FROM ai_metrics WHERE id=?", (metric_id,))
    conn.commit()


# -------------------- Evaluators --------------------


def _metric_keys_from_payload(conn: sqlite3.Connection, metrics: Iterable[Any]) -> list[int]:
    keys = _dedupe_str_list(metrics)
    metric_ids: list[int] = []
    for key in keys:
        metric_id = _resolve_metric_id(conn, key)
        if metric_id is None:
            raise ValueError(f"未知指标: {key}")
        metric_ids.append(metric_id)
    return metric_ids


def fetch_evaluators(
    conn: sqlite3.Connection,
    *,
    include_whitelist: bool = False,
    user: Optional[dict] = None,
) -> list[dict]:
    rules, whitelist_map, whitelist_detail = _load_visibility_maps(conn)
    preloaded = (rules, whitelist_map, whitelist_detail)
    try:
        is_admin = int(user.get("is_admin", 0)) == 1 if user else False
    except Exception:
        is_admin = False
    try:
        rows = conn.execute(
            "SELECT id, key, label_zh, description, prompt, active, created_at, updated_at FROM evaluators ORDER BY id"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    metric_map: dict[int, list[str]] = {}
    try:
        metric_rows = conn.execute(
            """
            SELECT em.evaluator_id, m.key
            FROM evaluator_metrics AS em
            JOIN ai_metrics AS m ON m.id = em.metric_id
            ORDER BY m.sort_order ASC, m.id ASC
            """
        ).fetchall()
        for ev_id, metric_key in metric_rows:
            metric_map.setdefault(int(ev_id), []).append(str(metric_key))
    except sqlite3.OperationalError:
        metric_map = {}
    result: list[dict] = []
    for row in rows:
        key = str(row["key"])
        rule = rules.get(("evaluator", key))
        can_view, reason = can_access_resource(conn, "evaluator", key, user, preloaded=preloaded)
        if not can_view and not is_admin:
            continue
        eval_id = int(row["id"])
        result.append(
            {
                "id": eval_id,
                "key": key,
                "label_zh": row["label_zh"],
                "description": row["description"],
                "prompt": row["prompt"],
                "active": int(row["active"] or 0),
                "metrics": _dedupe_str_list(metric_map.get(eval_id, [])),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "visibility": (rule.get("visibility") if rule else "public") or "public",
                "whitelist_user_ids": (
                    sorted(whitelist_map.get(rule["id"], set())) if (include_whitelist and rule) else None
                ),
                "whitelist_users": (
                    whitelist_detail.get(rule["id"], []) if (include_whitelist and rule) else None
                ),
                "whitelist_count": len(whitelist_map.get(rule["id"], set())) if rule else 0,
                "visibility_reason": reason or ("admin" if is_admin else "public"),
            }
        )
    return result


def create_evaluator(conn: sqlite3.Connection, payload: dict, *, actor_user_id: Optional[int] = None) -> int:
    cur = conn.cursor()
    key = str(payload.get("key") or "").strip()
    label = str(payload.get("label_zh") or "").strip()
    description = payload.get("description")
    prompt = payload.get("prompt")
    active_raw = payload.get("active", 1)
    metrics_raw = payload.get("metrics") or []
    visibility_raw = payload.get("visibility", "public")
    whitelist_ids_raw = payload.get("whitelist_user_ids")
    if not key:
        raise ValueError("评估器 key 不能为空")
    if not label:
        raise ValueError("评估器名称不能为空")
    try:
        active_flag = 1 if int(active_raw) else 0
    except (TypeError, ValueError):
        active_flag = 1
    metric_ids: list[int]
    try:
        metric_ids = _metric_keys_from_payload(conn, metrics_raw)
    except sqlite3.OperationalError:
        metric_ids = []
    if not metric_ids:
        try:
            metric_ids = [int(row[0]) for row in cur.execute("SELECT id FROM ai_metrics WHERE active=1").fetchall()]
        except sqlite3.OperationalError:
            metric_ids = []
    cur.execute(
        """
        INSERT INTO evaluators (key, label_zh, description, prompt, active)
        VALUES (?, ?, ?, ?, ?)
        """,
        (key, label, description, prompt, active_flag),
    )
    ev_id = int(cur.execute("SELECT last_insert_rowid()").fetchone()[0])
    if metric_ids:
        cur.executemany(
            "INSERT OR IGNORE INTO evaluator_metrics (evaluator_id, metric_id) VALUES (?, ?)",
            [(ev_id, mid) for mid in metric_ids],
        )
    _ensure_visibility_rule(
        conn,
        "evaluator",
        key,
        visibility=_normalize_visibility_value(visibility_raw),
        whitelist_user_ids=whitelist_ids_raw if whitelist_ids_raw is not None else None,
        actor_user_id=actor_user_id,
    )
    conn.commit()
    return ev_id


def update_evaluator(
    conn: sqlite3.Connection,
    evaluator_id: int,
    payload: dict,
    *,
    actor_user_id: Optional[int] = None,
) -> None:
    cur = conn.cursor()
    existing = cur.execute(
        "SELECT id, key FROM evaluators WHERE id=?",
        (evaluator_id,),
    ).fetchone()
    if not existing:
        raise ValueError("未找到评估器")
    existing_key = str(existing["key"])
    label = payload.get("label_zh")
    description = payload.get("description")
    prompt = payload.get("prompt")
    active = payload.get("active")
    metrics = payload.get("metrics", _MISSING)
    raw_visibility = payload.get("visibility", _MISSING)
    raw_whitelist = payload.get("whitelist_user_ids", _MISSING)
    updates: list[str] = []
    params: list[Any] = []
    if label is not None:
        name = str(label).strip()
        if not name:
            raise ValueError("评估器名称不能为空")
        updates.append("label_zh=?")
        params.append(name)
    if description is not None:
        updates.append("description=?")
        params.append(description)
    if prompt is not None:
        updates.append("prompt=?")
        params.append(prompt)
    if active is not None:
        try:
            active_flag = 1 if int(active) else 0
        except (TypeError, ValueError):
            active_flag = 1
        updates.append("active=?")
        params.append(active_flag)
    if updates:
        updates.append("updated_at=CURRENT_TIMESTAMP")
        cur.execute(
            f"UPDATE evaluators SET {', '.join(updates)} WHERE id=?",
            [*params, evaluator_id],
        )
    if metrics is not _MISSING:
        try:
            metric_ids = _metric_keys_from_payload(conn, metrics or [])
        except sqlite3.OperationalError:
            metric_ids = []
        cur.execute("DELETE FROM evaluator_metrics WHERE evaluator_id=?", (evaluator_id,))
        if metric_ids:
            cur.executemany(
                "INSERT OR IGNORE INTO evaluator_metrics (evaluator_id, metric_id) VALUES (?, ?)",
                [(evaluator_id, mid) for mid in metric_ids],
            )
    if raw_visibility is not _MISSING or raw_whitelist is not _MISSING or existing_key:
        set_visibility_rule(
            conn,
            "evaluator",
            existing_key,
            visibility=raw_visibility,
            whitelist_user_ids=raw_whitelist,
            actor_user_id=actor_user_id,
        )
    else:
        _ensure_visibility_rule(conn, "evaluator", existing_key, actor_user_id=actor_user_id)
    conn.commit()


def delete_evaluator(conn: sqlite3.Connection, evaluator_id: int) -> None:
    cur = conn.cursor()
    existing = cur.execute("SELECT key FROM evaluators WHERE id=?", (evaluator_id,)).fetchone()
    if not existing:
        raise ValueError("未找到评估器")
    eval_key = str(existing[0])
    refs_class = cur.execute(
        "SELECT COUNT(1) FROM pipeline_class_evaluators WHERE evaluator_key=?",
        (eval_key,),
    ).fetchone()[0]
    refs_pipeline = cur.execute(
        "SELECT COUNT(1) FROM pipelines WHERE evaluator_key=?",
        (eval_key,),
    ).fetchone()[0]
    if refs_class or refs_pipeline:
        raise ValueError("评估器仍在使用中，无法删除")
    cur.execute("DELETE FROM evaluators WHERE id=?", (evaluator_id,))
    try:
        cur.execute(
            "DELETE FROM resource_visibility_rules WHERE resource_type='evaluator' AND resource_key=?",
            (eval_key,),
        )
    except Exception:
        pass
    conn.commit()


def get_evaluator_prompt(conn: sqlite3.Connection, evaluator_key: str) -> Optional[str]:
    try:
        row = conn.execute(
            "SELECT prompt FROM evaluators WHERE key=?",
            (evaluator_key,),
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row:
        return None
    prompt = row[0]
    if isinstance(prompt, (bytes, bytearray)):
        return prompt.decode("utf-8", errors="ignore")
    return str(prompt) if prompt is not None else None


def get_allowed_metric_keys(conn: sqlite3.Connection, evaluator_key: str) -> set[str]:
    try:
        rows = conn.execute(
            """
            SELECT m.key
            FROM evaluator_metrics AS em
            JOIN evaluators AS e ON e.id = em.evaluator_id
            JOIN ai_metrics AS m ON m.id = em.metric_id
            WHERE e.key=? AND m.active=1
            ORDER BY m.sort_order ASC, m.id ASC
            """,
            (evaluator_key,),
        ).fetchall()
    except sqlite3.OperationalError:
        return set()
    return {str(row[0]) for row in rows if row and row[0]}
