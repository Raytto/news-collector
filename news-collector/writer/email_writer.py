from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlencode, urlparse, urlunparse
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

DEFAULT_HOURS = 24
DEFAULT_SOURCE_BONUS: Dict[str, float] = {
    "openai.research": 3.0,
    "deepmind": 1.0,
    "qbitai-zhiku": 2.0,
}
DEFAULT_LIMIT_PER_CATEGORY = 10
DEFAULT_PER_SOURCE_CAP = 0  # <=0 表示不限制
FUTURE_PUBLISH_TOLERANCE = timedelta(hours=2)

WRITER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WRITER_DIR.parent
DATA_DIR = PROJECT_ROOT.parent / "data"
DB_PATH = DATA_DIR / "info.db"
OUTPUT_BASE = DATA_DIR / "output" / "email"


@dataclass(frozen=True)
class MetricDefinition:
    id: int
    key: str
    label_zh: str
    default_weight: Optional[float]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate Email HTML digest from SQLite (AI scored)")
    p.add_argument("--hours", type=int, default=DEFAULT_HOURS, help="时间窗口（小时，默认 24）")
    p.add_argument("--output", type=str, default="", help="输出 HTML 路径；留空自动生成")
    p.add_argument("--db", type=str, default=str(DB_PATH), help="SQLite 数据库路径 (默认 data/info.db)")
    p.add_argument("--categories", default="", help="分类白名单，逗号分隔（为空表示全部）")
    p.add_argument("--weights", default="", help="覆盖权重的 JSON，例如 {\"timeliness\":0.2,...}")
    p.add_argument("--source-bonus", default="", help="来源加成 JSON，例如 '{\"openai.research\": 2}'")
    p.add_argument(
        "--limit-per-cat",
        type=str,
        default="",
        help=(
            f"每个分类的最大条目数；支持整数或 JSON (如 '12' 或 '{{\"default\":10,\"tech\":5}}'；"
            f"默认 {DEFAULT_LIMIT_PER_CATEGORY})"
        ),
    )
    p.add_argument(
        "--per-source-cap",
        type=int,
        default=None,
        help="同一分类内每个来源的最大条目数（<=0 表示不限制；默认不限制）",
    )
    return p.parse_args()


def _env_pipeline_id() -> Optional[int]:
    raw = (os.getenv("PIPELINE_ID") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.OperationalError:
        return False
    return any(str(row[1]) == column for row in rows)


def parse_limit_config(raw: Any) -> Tuple[Dict[str, int], int]:
    limit_map: Dict[str, int] = {}
    default_limit = DEFAULT_LIMIT_PER_CATEGORY
    value: Any = raw
    if value is None:
        return limit_map, default_limit
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore").strip()
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return limit_map, default_limit
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError:
            try:
                default_limit = int(float(s))
            except (TypeError, ValueError):
                return limit_map, default_limit
            return limit_map, default_limit
        else:
            value = parsed
    if isinstance(value, (int, float)):
        default_limit = int(value)
        return limit_map, default_limit
    if isinstance(value, dict):
        temp_default = default_limit
        for key, val in value.items():
            if key is None:
                continue
            key_str = str(key).strip()
            if not key_str:
                continue
            try:
                int_val = int(val)
            except (TypeError, ValueError):
                continue
            if key_str.lower() == "default":
                temp_default = int_val
            else:
                limit_map[key_str] = int_val
        return limit_map, temp_default
    return limit_map, default_limit


def limit_for_category(limit_map: Dict[str, int], default_limit: int, category: str) -> int:
    return int(limit_map.get(category, default_limit))


def parse_weight_overrides(
    raw: str,
    valid_keys: Optional[Set[str]] = None,
    *,
    allow_negative: bool = False,
) -> Dict[str, float]:
    overrides: Dict[str, float] = {}
    data = raw.strip()
    if not data:
        return overrides
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError:
        return overrides
    if not isinstance(parsed, dict):
        return overrides
    for key, value in parsed.items():
        key_str = str(key)
        if valid_keys is not None and key_str not in valid_keys:
            continue
        if isinstance(value, (int, float)):
            value_f = float(value)
            if not allow_negative and value_f < 0:
                continue
            overrides[key_str] = value_f
    return overrides


def _load_pipeline_cfg(conn: sqlite3.Connection, pipeline_id: int) -> Dict[str, Any]:
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(pipeline_writers)")
    writer_cols = {row[1] for row in cur.fetchall()}
    has_limit_cols = {"limit_per_category", "per_source_cap"} <= writer_cols
    if has_limit_cols:
        w = cur.execute(
            """
            SELECT hours, COALESCE(weights_json,''), COALESCE(bonus_json,''),
                   limit_per_category, per_source_cap
            FROM pipeline_writers
            WHERE pipeline_id=?
            ORDER BY rowid DESC
            LIMIT 1
            """,
            (pipeline_id,),
        ).fetchone()
    else:
        w = cur.execute(
            """
            SELECT hours, COALESCE(weights_json,''), COALESCE(bonus_json,'')
            FROM pipeline_writers
            WHERE pipeline_id=?
            ORDER BY rowid DESC
            LIMIT 1
            """,
            (pipeline_id,),
        ).fetchone()
    f = cur.execute(
        """
        SELECT all_categories, COALESCE(categories_json,''), COALESCE(include_src_json,'')
        FROM pipeline_filters
        WHERE pipeline_id=?
        ORDER BY rowid DESC
        LIMIT 1
        """,
        (pipeline_id,),
    ).fetchone()
    metric_rows = cur.execute(
        """
        SELECT m.key, w.weight, w.enabled
        FROM pipeline_writer_metric_weights AS w
        JOIN ai_metrics AS m ON m.id = w.metric_id
        WHERE w.pipeline_id=?
        """,
        (pipeline_id,),
    ).fetchall()

    out: Dict[str, Any] = {}
    if w:
        out["hours"] = int(w[0]) if w[0] is not None else None
        out["weights_json"] = str(w[1] or "")
        out["bonus_json"] = str(w[2] or "")
        if has_limit_cols:
            out["limit_per_category"] = w[3]
            out["per_source_cap"] = int(w[4]) if w[4] is not None else None
    if f:
        out["all_categories"] = int(f[0]) if f[0] is not None else 1
        out["categories_json"] = str(f[1] or "")
        out["include_src_json"] = str(f[2] or "")
    if metric_rows:
        out["metric_weight_rows"] = [
            {"key": row[0], "weight": float(row[1]), "enabled": int(row[2] or 0)}
            for row in metric_rows
        ]
    return out


def _load_pipeline_meta(conn: sqlite3.Connection, pipeline_id: int) -> Dict[str, Any]:
    env_key = (os.getenv("PIPELINE_EVALUATOR_KEY") or "").strip()
    if env_key:
        return {"evaluator_key": env_key}
    cur = conn.cursor()
    try:
        row = cur.execute("SELECT evaluator_key FROM pipelines WHERE id=?", (pipeline_id,)).fetchone()
    except sqlite3.OperationalError:
        row = None
    return {"evaluator_key": str(row[0]) if row and row[0] else "news_evaluator"}


def try_parse_dt(value: str) -> Optional[datetime]:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d",
    ):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None


def human_time(publish: str) -> str:
    dt = try_parse_dt(publish)
    if not dt:
        return publish
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M 北京时间")


def canonical_link_key(link: str) -> str:
    raw = str(link or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw

    path = unquote(parsed.path or "")
    lower_path = path.lower()
    marker = "/index.php/"
    while marker in lower_path:
        idx = lower_path.find(marker)
        path = path[:idx] + "/" + path[idx + len(marker):]
        lower_path = path.lower()
    if lower_path.endswith("/index.php"):
        path = path[: -len("/index.php")] or "/"
    if len(path) > 1:
        path = path.rstrip("/")

    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            parsed.query,
            "",
        )
    )


def load_active_metrics(
    conn: sqlite3.Connection,
    *,
    allowed_keys: Optional[Set[str]] = None,
    pipeline_keys: Optional[Set[str]] = None,
) -> List[MetricDefinition]:
    try:
        rows = conn.execute(
            """
            SELECT id, key, label_zh, default_weight
            FROM ai_metrics
            WHERE active = 1
            ORDER BY sort_order ASC, id ASC
            """
        ).fetchall()
    except sqlite3.OperationalError as exc:
        raise SystemExit("缺少 AI 指标定义表 (ai_metrics)，请先运行 evaluator 初始化。") from exc
    metrics = [
        MetricDefinition(
            id=row[0],
            key=row[1],
            label_zh=row[2],
            default_weight=row[3],
        )
        for row in rows
    ]
    if allowed_keys:
        metrics = [m for m in metrics if m.key in allowed_keys]
    if pipeline_keys:
        metrics = [m for m in metrics if m.key in pipeline_keys]
    if not metrics:
        raise SystemExit("缺少匹配的指标，无法生成邮件摘要")
    return metrics


def load_allowed_metric_keys(conn: sqlite3.Connection, evaluator_key: str) -> Set[str]:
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


def derive_pipeline_metric_keys(
    metric_weight_rows: Optional[List[Dict[str, Any]]],
    weights_json: str,
) -> Set[str]:
    keys: Set[str] = set()
    if metric_weight_rows:
        for row in metric_weight_rows:
            key = str(row.get("key") or "").strip()
            if not key:
                continue
            enabled = row.get("enabled", 1)
            if int(enabled or 0):
                keys.add(key)
    if weights_json:
        try:
            parsed = json.loads(weights_json)
        except Exception:
            parsed = None
        if isinstance(parsed, dict):
            for key in parsed.keys():
                text = str(key).strip()
                if text:
                    keys.add(text)
    return keys


def resolve_weights(
    metrics: Sequence[MetricDefinition],
    metric_weight_rows: Optional[List[Dict[str, Any]]],
    weights_json: str,
    cli_override: str,
) -> Dict[str, float]:
    valid_keys = {m.key for m in metrics}
    weights = {m.key: float(m.default_weight or 0.0) for m in metrics}
    active_keys = set(valid_keys)

    if metric_weight_rows:
        active_keys = {
            str(row.get("key"))
            for row in metric_weight_rows
            if row.get("enabled")
        }
        for row in metric_weight_rows:
            key = str(row.get("key") or "")
            if key not in valid_keys:
                continue
            weight = float(row.get("weight") or 0.0)
            weights[key] = max(0.0, weight)
        for key in valid_keys - active_keys:
            weights[key] = 0.0
        if not active_keys:
            for key in list(weights.keys()):
                weights[key] = 0.0
    else:
        for key, value in parse_weight_overrides(weights_json, valid_keys).items():
            weights[key] = max(0.0, value)
        active_keys = {key for key, value in weights.items() if value > 0}

    for key, value in parse_weight_overrides(cli_override, valid_keys).items():
        weights[key] = max(0.0, value)
        if value > 0:
            active_keys.add(key)
        elif key in active_keys and value == 0:
            active_keys.remove(key)

    if active_keys:
        for key in list(weights.keys()):
            if key not in active_keys:
                weights[key] = 0.0
    return weights


def compute_weighted_score(scores: Dict[str, int], weights: Dict[str, float]) -> float:
    total = 0.0
    wsum = 0.0
    for key, weight in weights.items():
        if weight <= 0:
            continue
        total += float(scores.get(key, 0)) * weight
        wsum += weight
    if wsum <= 0:
        return 0.0
    score = total / wsum
    return round(max(1.0, min(5.0, score)), 2)


def load_article_scores(conn: sqlite3.Connection, evaluator_key: str = "news_evaluator") -> List[Dict[str, Any]]:
    scoped_scores = _has_column(conn, "info_ai_scores", "evaluator_key")
    review_has_concepts = _has_column(conn, "info_ai_review", "ai_key_concepts")
    review_has_summary_long = _has_column(conn, "info_ai_review", "ai_summary_long")
    review_has_eval = _has_column(conn, "info_ai_review", "evaluator_key")
    extended = review_has_concepts or review_has_summary_long
    try:
        if scoped_scores:
            review_filter = "AND r.evaluator_key=?" if review_has_eval else ""
            params: Tuple[Any, ...]
            if review_filter:
                params = (evaluator_key, evaluator_key)
            else:
                params = (evaluator_key,)
            rows = conn.execute(
                f"""
                SELECT
                    i.id,
                    i.category,
                    i.source,
                    i.publish,
                    i.title,
                    i.link,
                    i.store_link,
                    r.ai_comment,
                    r.ai_summary,
                    r.ai_key_concepts,
                    r.ai_summary_long,
                    m.key,
                    s.score
                FROM info AS i
                JOIN info_ai_scores AS s ON s.info_id = i.id AND s.evaluator_key=?
                JOIN ai_metrics AS m ON m.id = s.metric_id AND m.active = 1
                LEFT JOIN info_ai_review AS r ON r.info_id = i.id {review_filter}
                """,
                params,
            ).fetchall()
        else:
            # Legacy single-evaluator scores table
            rows = conn.execute(
                """
                SELECT
                    i.id,
                    i.category,
                    i.source,
                    i.publish,
                    i.title,
                    i.link,
                    i.store_link,
                    r.ai_comment,
                    r.ai_summary,
                    r.ai_key_concepts,
                    r.ai_summary_long,
                    m.key,
                    s.score
                FROM info AS i
                JOIN info_ai_scores AS s ON s.info_id = i.id
                JOIN ai_metrics AS m ON m.id = s.metric_id AND m.active = 1
                LEFT JOIN info_ai_review AS r ON r.info_id = i.id
                """,
            ).fetchall()
            extended = review_has_concepts or review_has_summary_long
    except sqlite3.OperationalError:
        try:
            if scoped_scores:
                review_filter = "AND r.evaluator_key=?" if review_has_eval else ""
                params = (evaluator_key, evaluator_key) if review_filter else (evaluator_key,)
                rows = conn.execute(
                    f"""
                    SELECT
                        i.id,
                        i.category,
                        i.source,
                        i.publish,
                        i.title,
                        i.link,
                        i.store_link,
                        r.ai_comment,
                        r.ai_summary,
                        m.key,
                        s.score
                    FROM info AS i
                    JOIN info_ai_scores AS s ON s.info_id = i.id AND s.evaluator_key=?
                    JOIN ai_metrics AS m ON m.id = s.metric_id AND m.active = 1
                    LEFT JOIN info_ai_review AS r ON r.info_id = i.id {review_filter}
                    """,
                    params,
                ).fetchall()
                extended = False
            else:
                rows = conn.execute(
                    """
                    SELECT
                        i.id,
                        i.category,
                        i.source,
                        i.publish,
                        i.title,
                        i.link,
                        i.store_link,
                        r.ai_comment,
                        r.ai_summary,
                        m.key,
                        s.score
                    FROM info AS i
                    JOIN info_ai_scores AS s ON s.info_id = i.id
                    JOIN ai_metrics AS m ON m.id = s.metric_id AND m.active = 1
                    LEFT JOIN info_ai_review AS r ON r.info_id = i.id
                    """,
                ).fetchall()
                extended = False
        except sqlite3.OperationalError as exc:
            raise SystemExit("缺少 AI 评分数据表 (info_ai_scores)，请先运行 evaluator 生成评分。") from exc
    articles: Dict[int, Dict[str, Any]] = {}
    for row in rows:
        info_id = int(row[0])
        article = articles.setdefault(
            info_id,
            {
                "id": info_id,
                "category": str(row[1] or ""),
                "source": str(row[2] or ""),
                "publish": str(row[3] or ""),
                "title": str(row[4] or ""),
                "link": str(row[5] or ""),
                "store_link": str(row[6] or ""),
                "ai_comment": str(row[7] or ""),
                "ai_summary": str(row[8] or ""),
                "ai_key_concepts": (row[9] if extended else None),
                "ai_summary_long": (str(row[10] or "") if extended else ""),
                "scores": {},
            },
        )
        metric_key = str(row[11] if extended else row[9])
        score = int(row[12] if extended else row[10])
        article["scores"][metric_key] = score
    return list(articles.values())


def apply_limits(
    entries: List[Dict[str, Any]],
    limit_map: Dict[str, int],
    limit_default: int,
    per_source_cap: int,
) -> List[Dict[str, Any]]:
    if (not limit_map and limit_default <= 0) and (per_source_cap is None or per_source_cap <= 0):
        return entries
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for entry in entries:
        cat = str(entry.get("category") or "")
        by_cat.setdefault(cat, []).append(entry)

    trimmed: List[Dict[str, Any]] = []
    for cat, items in by_cat.items():
        sorted_items = sorted(
            items,
            key=lambda e: (
                float(e.get("final_score") or 0.0),
                try_parse_dt(e.get("publish", "") or "") or datetime.min.replace(tzinfo=timezone.utc),
            ),
            reverse=True,
        )
        per_src_counts: Dict[str, int] = {}
        kept: List[Dict[str, Any]] = []
        cat_limit = limit_for_category(limit_map, limit_default, cat)
        for it in sorted_items:
            if per_source_cap is not None and per_source_cap > 0:
                src = str(it.get("source") or "")
                seen = per_src_counts.get(src, 0)
                if seen >= per_source_cap:
                    continue
                per_src_counts[src] = seen + 1
            kept.append(it)
            if cat_limit > 0 and len(kept) >= cat_limit:
                break
        trimmed.extend(kept)
    return trimmed


def render_html(
    entries: List[Dict[str, Any]],
    hours: int,
    weights: Dict[str, float],
    metrics: Sequence[MetricDefinition],
    recipient_email: Optional[str] = None,
    unsubscribe_url: Optional[str] = None,
    manage_url: Optional[str] = None,
) -> str:
    from collections import defaultdict

    by_cat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    count = 0
    for e in entries:
        by_cat[e.get("category", "")].append(e)
        count += 1

    now_bj = datetime.now(timezone(timedelta(hours=8)))
    head = f"""<!doctype html>
<html lang=\"zh-CN\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>最近 {hours} 小时资讯汇总</title>
</head>
<body style=\"margin:0;padding:12px 8px;background:#ffffff;color:#111111;font:15px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans', 'PingFang SC','Hiragino Sans GB','Microsoft YaHei', sans-serif;\">
"""

    # Compliance: salutation + intro (unsubscribe links are placed in footer)
    salutation = "尊敬的订阅用户"
    if recipient_email:
        try:
            local = str(recipient_email).split("@", 1)[0]
            if local:
                salutation = f"尊敬的 {escape(local)} 用户"
        except Exception:
            pass
    # Unsubscribe link suppressed per request

    header = f"""
<h1 style=\"font-size:18px;margin:0 0 6px;\">最近 {hours} 小时资讯汇总</h1>
<p style=\"color:#6b7280;font-size:13px;margin:0 0 12px;\">生成时间：{now_bj.strftime('%Y-%m-%d %H:%M 北京时间')} · 合计：{count} 条</p>
<div style=\"border:1px solid #e2e8f0;background:#f8fafc;color:#334155;padding:10px 12px;border-radius:8px;margin:8px 0 12px;font-size:13px;\">
  <p style=\"margin:0 0 6px;\">{salutation}，您好！</p>
  <p style=\"margin:0 0 6px;\">本邮件为 {hours} 小时资讯简报，由情报鸭自动整理公开来源资讯（不含商业广告与诱导），仅用于学习与行业参考。</p>
  
</div>
"""

    active_metrics = [m for m in metrics if weights.get(m.key, 0.0) > 0]
    if not active_metrics:
        active_metrics = list(metrics)

    def _render_article_card(entry: Dict[str, Any]) -> str:
        publish = entry.get("publish", "")
        dt = try_parse_dt(publish)
        if dt:
            dt_bj = dt.astimezone(timezone(timedelta(hours=8)))
            iso = dt_bj.isoformat()
            shown = human_time(publish)
        else:
            iso = escape(publish)
            shown = escape(publish)
        link = escape(entry.get("link", ""))
        source = entry.get("source", "") or ""
        raw_title = entry.get("title", "") or ""
        title = escape(raw_title)
        scores = entry.get("scores") or {}
        # Retain fields for later use if present
        comment = entry.get("ai_comment", "")
        summary = entry.get("ai_summary", "")
        concepts_raw = entry.get("ai_key_concepts")
        summary_long = entry.get("ai_summary_long", "")
        final_score = float(entry.get("final_score") or 0.0)
        if scores:
            rounded = int(final_score + 0.5)
            rounded = max(1, min(5, rounded))
            stars = "★" * rounded + "☆" * (5 - rounded)
            bonus = entry.get("bonus")
            bonus_note = ""
            if bonus:
                sign = "+" if bonus > 0 else ""
                bonus_note = f"（手动加成 {sign}{bonus:g}）"
            # Normalize concepts
            concept_items: List[str] = []
            if concepts_raw:
                try:
                    if isinstance(concepts_raw, (bytes, bytearray)):
                        concepts_raw = concepts_raw.decode("utf-8", errors="ignore")
                    if isinstance(concepts_raw, str):
                        txt = concepts_raw.strip()
                        if txt.startswith("[") and txt.endswith("]"):
                            parsed = json.loads(txt)
                            if isinstance(parsed, list):
                                concept_items = [str(x).strip() for x in parsed if str(x).strip()]
                        else:
                            normalized = txt.replace("，", ",").replace("、", ",").replace(";", ",")
                            concept_items = [p.strip() for p in normalized.split(",") if p.strip()]
                    elif isinstance(concepts_raw, (list, tuple)):
                        concept_items = [str(x).strip() for x in concepts_raw if str(x).strip()]
                except Exception:
                    concept_items = []
            if len(concept_items) > 5:
                concept_items = concept_items[:5]

            # One-line concept and summary blocks (no extra line breaks)
            concept_line_html = ""
            if concept_items:
                tags = " ".join(f"#{escape(it)}" for it in concept_items)
                concept_line_html = (
                    f"<p style=\"margin:6px 0 0;\"><span style=\"font-weight:600;\">关键概念：</span>{tags}</p>"
                )

            brief_line_html = ""
            if summary_long.strip():
                one_line = " ".join(summary_long.strip().split())
                brief_line_html = (
                    f"<p style=\"margin:6px 0 0;\"><span style=\"font-weight:600;\">摘要：</span>{escape(one_line)}</p>"
                )

            # Build metric chips "label score" without colon
            metric_chip_items = []
            for m in active_metrics:
                sc = scores.get(m.key)
                if sc is None:
                    continue
                metric_chip_items.append(f'<span class="chip">{escape(m.label_zh)} {int(sc)}</span>')
            metric_chips_html = "".join(metric_chip_items)

            # Dense, inline layout: stars + number + metric chips in one row when possible
            bonus_compact = ""
            if bonus:
                sign = "+" if bonus > 0 else ""
                bonus_compact = f"<span class=\"bonus\">{sign}{bonus:g}</span>"

            rating_html = (
                "<div style=\"background:#fff8e6;border:1px solid #f5d7a7;border-radius:6px;"
                "padding:6px 8px;color:#7c3e07;font-size:14px;line-height:1.5;\">"
                f"<span style=\"color:#f59e0b;\">{stars}</span> "
                f"<span style=\"color:#7c3e07;\">{final_score:.2f}/5</span>"
                f"<span style=\"color:#7c3e07;\">{bonus_compact}</span>"
                f"{concept_line_html}{brief_line_html}"
                "</div>"
            )
        else:
            rating_html = "<div style=\"background:#fff7ed;border:1px dashed #f59e0b;color:#b45309;border-radius:6px;padding:6px 8px;font-size:14px;\">评分：暂无数据</div>"
        card = [
            "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" style=\"border:1px solid #e5e7eb;border-radius:8px;background:#ffffff;margin:0 0 12px;\">",
            "<tr><td style=\"padding:10px 12px 4px;\">",
            f"<a href=\"{link}\" target=\"_blank\" rel=\"noopener noreferrer\" style=\"display:block;font-size:16px;font-weight:600;color:#1a73e8;text-decoration:none;\">{title}</a>",
            "</td></tr>",
            "<tr><td style=\"padding:0 12px 6px;color:#6b7280;font-size:12px;\">",
            f"<time datetime=\"{iso}\">{shown}</time> <span style=\"color:#6b7280;\">From: {escape(source)}</span>",
            "</td></tr>",
            "<tr><td style=\"padding:6px 12px;\">",
            rating_html,
            "</td></tr>",
            "</table>"
        ]
        return "".join(card)

    categories = list(by_cat.keys())

    def cat_key(c: str) -> Tuple[int, str]:
        if c == "game":
            return (0, "")
        if c:
            return (1, c.lower())
        return (2, "")

    categories.sort(key=cat_key)

    sections: List[str] = []
    for cat in categories:
        label = cat or "(未分类)"
        sections.append(f"<h2 style=\"font-size:15px;margin:18px 0 8px;padding-top:6px;border-top:1px solid #eef2f7;color:#334155;\">{escape(label)}</h2>")
        cat_entries = sorted(
            by_cat[cat],
            key=lambda e: (
                float(e.get("final_score") or 0.0),
                try_parse_dt(e.get("publish", "") or "") or datetime.min.replace(tzinfo=timezone.utc),
            ),
            reverse=True,
        )
        for entry in cat_entries:
            sections.append(_render_article_card(entry))

    footer_block = ""
    footer_lines: List[str] = []
    if unsubscribe_url:
        footer_lines.append(
            f"<p style=\"margin:4px 0;\"><a style=\"color:#64748b;text-decoration:underline;\" href=\"{escape(unsubscribe_url)}\" target=\"_blank\" rel=\"noopener noreferrer\">退订本邮件</a></p>"
        )
    if manage_url:
        footer_lines.append(
            f"<p style=\"margin:4px 0;\"><a style=\"color:#64748b;text-decoration:underline;\" href=\"{escape(manage_url)}\" target=\"_blank\" rel=\"noopener noreferrer\">管理我的订阅</a></p>"
        )
    if footer_lines:
        footer_block = (
            "<div style=\"border-top:1px solid #e5e7eb;margin:18px 0 0;padding:12px 4px 0;color:#475569;font-size:13px;\">"
            "<p style=\"margin:0 0 6px;color:#94a3b8;font-size:12px;\">如果不想再收到此类邮件：</p>"
            + "".join(footer_lines)
            + "</div>"
        )

    tail = "\n</body>\n</html>\n"
    return head + header + "\n".join(sections) + footer_block + tail


def main() -> None:
    args = parse_args()
    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"数据库不存在: {db_path}")

    OUTPUT_BASE.mkdir(parents=True, exist_ok=True)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        out_path = OUTPUT_BASE / f"{ts}-email.html"

    weights_cli_override = args.weights
    bonus_cli_override = args.source_bonus
    categories_filter: List[str] = []
    all_categories_flag = 1
    limit_map: Dict[str, int] = {}
    limit_default = DEFAULT_LIMIT_PER_CATEGORY
    per_source_cap = DEFAULT_PER_SOURCE_CAP
    effective_hours = max(1, int(args.hours))

    pid = _env_pipeline_id()
    recipient_email: Optional[str] = None
    # Frontend links
    frontend_base = (os.getenv("FRONTEND_BASE_URL") or "").strip().rstrip("/")
    unsubscribe_url: str = ""
    manage_url: str = ""
    evaluator_key = "news_evaluator"
    include_sources: Set[str] = set()

    with sqlite3.connect(str(db_path)) as conn:
        metric_weight_rows: Optional[List[Dict[str, Any]]] = None
        pipeline_weights_json = ""
        source_bonus = DEFAULT_SOURCE_BONUS.copy()
        pipeline_metric_keys: Set[str] = set()

        def _load_delivery_email(conn: sqlite3.Connection, pipeline_id: int) -> Optional[str]:
            try:
                row = conn.execute(
                    "SELECT email FROM pipeline_deliveries_email WHERE pipeline_id=? ORDER BY rowid DESC LIMIT 1",
                    (pipeline_id,),
                ).fetchone()
                if row and row[0]:
                    return str(row[0]).strip()
            except Exception:
                pass
            return None

        if pid is not None:
            cfg = _load_pipeline_cfg(conn, pid)
            meta = _load_pipeline_meta(conn, pid)
            evaluator_key = str(meta.get("evaluator_key") or "news_evaluator")
            if isinstance(cfg.get("hours"), int) and int(cfg["hours"]) > 0:
                effective_hours = int(cfg["hours"])
            pipeline_weights_json = cfg.get("weights_json", "")
            metric_weight_rows = cfg.get("metric_weight_rows")
            pipeline_metric_keys = derive_pipeline_metric_keys(metric_weight_rows, pipeline_weights_json)

            bonus_json = cfg.get("bonus_json", "")
            if bonus_json:
                for key, value in parse_weight_overrides(
                    bonus_json,
                    None,
                    allow_negative=True,
                ).items():
                    source_bonus[str(key)] = value

            raw_all_cats = cfg.get("all_categories", 1)
            all_cats = 1 if raw_all_cats is None else int(raw_all_cats)
            all_categories_flag = all_cats
            if all_cats == 0:
                try:
                    cats = json.loads(cfg.get("categories_json") or "[]")
                    if isinstance(cats, list):
                        categories_filter = [str(c).strip() for c in cats if str(c).strip()]
                except json.JSONDecodeError:
                    pass

            limit_raw = cfg.get("limit_per_category")
            if limit_raw not in (None, ""):
                limit_map, limit_default = parse_limit_config(limit_raw)
            if cfg.get("per_source_cap") is not None:
                try:
                    per_source_cap = int(cfg["per_source_cap"])
                except (TypeError, ValueError):
                    pass
            if cfg.get("include_src_json"):
                try:
                    parsed = json.loads(cfg.get("include_src_json") or "[]")
                    if isinstance(parsed, list):
                        include_sources = {str(x).strip() for x in parsed if str(x).strip()}
                except json.JSONDecodeError:
                    pass
            recipient_email = _load_delivery_email(conn, pid)

        print(f"[WRITER] pipeline={pid} using hours={effective_hours}")
        if str(os.getenv("DEBUG_PIPELINE_FILTER", "")).strip().lower() in {"1", "true", "yes"}:
            print(
                f"[WRITER-DEBUG] pipeline={pid} all_categories={all_categories_flag} "
                f"categories={categories_filter} include_sources={sorted(include_sources)} cfg={cfg}",
                file=sys.stderr,
            )
        allowed_metric_keys = load_allowed_metric_keys(conn, evaluator_key)
        metrics = load_active_metrics(
            conn,
            allowed_keys=allowed_metric_keys if allowed_metric_keys else None,
            pipeline_keys=pipeline_metric_keys if pipeline_metric_keys else None,
        )
        metric_keys = {m.key for m in metrics}
        weights = resolve_weights(metrics, metric_weight_rows, pipeline_weights_json, weights_cli_override)

        if bonus_cli_override.strip():
            for key, value in parse_weight_overrides(
                bonus_cli_override,
                None,
                allow_negative=True,
            ).items():
                source_bonus[str(key)] = value
        if args.categories.strip():
            categories_filter = [c.strip() for c in args.categories.split(",") if c.strip()]
            all_categories_flag = 0
        if args.limit_per_cat and args.limit_per_cat.strip():
            limit_map, limit_default = parse_limit_config(args.limit_per_cat)
        if args.per_source_cap is not None:
            per_source_cap = int(args.per_source_cap)

        articles = load_article_scores(conn, evaluator_key=evaluator_key)

    if frontend_base:
        manage_url = frontend_base + "/"
        if recipient_email:
            qs = {"email": recipient_email, "reason": "email_footer"}
            if pid is not None:
                qs["pipeline_id"] = pid
            unsubscribe_url = f"{frontend_base}/unsubscribe?{urlencode(qs)}"

    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(hours=max(1, effective_hours))
    max_publish_time = now_utc + FUTURE_PUBLISH_TOLERANCE
    entries: List[Dict[str, Any]] = []
    seen_links: Set[str] = set()

    for article in articles:
        dt = try_parse_dt(article.get("publish", ""))
        if not dt or dt < cutoff or dt > max_publish_time:
            continue
        category = article.get("category", "")
        source = article.get("source", "")
        if all_categories_flag == 0:
            allowed = False
            if categories_filter and category in categories_filter:
                allowed = True
            if not allowed and source in include_sources:
                allowed = True
            if not allowed:
                continue
        link = article.get("link", "").strip()
        if not link:
            continue
        # 使用原始标题，去除“一句话总结”作为标题的回退
        title = article.get("title", "").strip()
        if not title:
            continue
        link_key = canonical_link_key(link)
        if link_key in seen_links:
            continue
        seen_links.add(link_key)
        link = link_key or link
        scores = {key: int(value) for key, value in article.get("scores", {}).items() if key in metric_keys}
        weighted = compute_weighted_score(scores, weights)
        if weighted <= 0:
            continue
        bonus = float(source_bonus.get(article.get("source", ""), 0.0))
        if bonus:
            weighted = round(max(1.0, min(5.0, weighted + bonus)), 2)
        entry = {
            "id": article["id"],
            "category": category,
            "source": article.get("source", ""),
            "publish": article.get("publish", ""),
            "title": title,
            "link": link,
            "scores": scores,
            "ai_comment": article.get("ai_comment", ""),
            "ai_summary": article.get("ai_summary", ""),
            "ai_key_concepts": article.get("ai_key_concepts"),
            "ai_summary_long": article.get("ai_summary_long", ""),
            "final_score": weighted,
            "bonus": bonus if bonus else None,
        }
        entries.append(entry)

    if not entries:
        print("没有符合条件的资讯，未生成文件")
        return

    entries = apply_limits(entries, limit_map, limit_default, per_source_cap)
    # Optional global cap to reduce size/link density for deliverability
    try:
        max_items = int(os.getenv("EMAIL_MAX_ITEMS", "0") or 0)
    except Exception:
        max_items = 0
    if max_items and max_items > 0 and len(entries) > max_items:
        entries = entries[:max_items]
    if not entries:
        print("没有符合条件的资讯，未生成文件")
        return

    html = render_html(entries, effective_hours, weights, metrics, recipient_email, unsubscribe_url or None, manage_url or None)
    out_path.write_text(html, encoding="utf-8")
    print(f"已生成: {out_path}")


if __name__ == "__main__":
    main()
