from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


STAGES: Tuple[Dict[str, Any], ...] = (
    {"key": "collect", "label": "源爬取", "weight": 0.2},
    {"key": "evaluate", "label": "AI评估", "weight": 0.3},
    {"key": "write", "label": "撰写", "weight": 0.3},
    {"key": "deliver", "label": "发送", "weight": 0.2},
)

DEFAULT_FILE = Path(__file__).resolve().parent / "data" / "pipeline_progress.json"


def _now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _load(path: Path) -> Dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    return {}


def _dump(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _ensure_run(data: Dict[str, Any], run_id: str, pipeline_id: int, pipeline_name: Optional[str]) -> Dict[str, Any]:
    run = data.get(run_id)
    if not isinstance(run, dict):
        stages = [
            {"key": stage["key"], "label": stage["label"], "status": "waiting", "progress": 0.0, "total": None, "done": 0, "skipped": 0}
            for stage in STAGES
        ]
        run = {
            "run_id": run_id,
            "pipeline_id": int(pipeline_id),
            "pipeline_name": pipeline_name,
            "status": "running",
            "message": "",
            "stages": stages,
            "started_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        data[run_id] = run
    return run


def init_run(path: Path, run_id: str, pipeline_id: int, pipeline_name: Optional[str] = None) -> None:
    data = _load(path)
    _ensure_run(data, run_id, pipeline_id, pipeline_name)
    _dump(path, data)


def _clamp_progress(value: Optional[float]) -> float:
    if value is None:
        return 0.0
    try:
        v = float(value)
    except Exception:
        return 0.0
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def update_stage(
    path: Path,
    run_id: str,
    pipeline_id: int,
    stage_key: str,
    *,
    status: Optional[str] = None,
    total: Optional[int] = None,
    done: Optional[int] = None,
    skipped: Optional[int] = None,
    message: Optional[str] = None,
) -> None:
    data = _load(path)
    run = _ensure_run(data, run_id, pipeline_id, None)
    stages: List[Dict[str, Any]] = run.get("stages") or []
    for stage in stages:
        if stage.get("key") != stage_key:
            continue
        if total is not None:
            stage["total"] = int(total)
        if done is not None:
            stage["done"] = max(0, int(done))
        if skipped is not None:
            stage["skipped"] = max(0, int(skipped))
        if message is not None:
            stage["message"] = message
        if stage.get("total"):
            t = int(stage["total"]) or 1
            d = int(stage.get("done") or 0)
            stage["progress"] = _clamp_progress(d / t)
        else:
            # fall back to provided progress or 0
            stage["progress"] = _clamp_progress(stage.get("progress"))
        current_status = stage.get("status") or "waiting"
        if status:
            stage["status"] = status
        else:
            if stage["progress"] >= 1.0:
                stage["status"] = "done"
            elif current_status == "waiting":
                stage["status"] = "running"
        break
    run["updated_at"] = _now_iso()
    data[run_id] = run
    _dump(path, data)


def mark_status(path: Path, run_id: str, pipeline_id: int, status: str, message: Optional[str] = None) -> None:
    data = _load(path)
    run = _ensure_run(data, run_id, pipeline_id, None)
    run["status"] = status
    if message is not None:
        run["message"] = message
    run["updated_at"] = _now_iso()
    data[run_id] = run
    _dump(path, data)


def _compute_overall(run: Dict[str, Any]) -> Tuple[float, int]:
    stage_index = 0
    percent = 0.0
    stages: List[Dict[str, Any]] = run.get("stages") or []
    weight_map = {stage["key"]: stage.get("weight", stage.get("Weight", 0)) for stage in STAGES}
    total_weight = sum(weight_map.values()) or 1.0
    for idx, stage in enumerate(stages):
        weight = weight_map.get(stage.get("key"), 0) / total_weight
        progress = _clamp_progress(stage.get("progress"))
        if stage.get("status") == "done" and progress < 1.0:
            progress = 1.0
        percent += weight * progress
        if stage.get("status") not in {"done", "failed"} and progress < 1.0:
            stage_index = idx
            break
        stage_index = idx
    return percent, stage_index


def latest_for_pipeline(path: Path, pipeline_id: int, run_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    data = _load(path)
    if not data:
        return None
    candidates = []
    for _, entry in data.items():
        if not isinstance(entry, dict):
            continue
        if int(entry.get("pipeline_id") or -1) != int(pipeline_id):
            continue
        candidates.append(entry)
    if not candidates:
        return None
    if run_id:
        for entry in candidates:
            if entry.get("run_id") == run_id:
                percent, idx = _compute_overall(entry)
                entry = dict(entry)
                entry["overall_percent"] = percent
                entry["stage_index"] = idx
                return entry
    latest = sorted(candidates, key=lambda x: x.get("updated_at") or "", reverse=True)[0]
    percent, idx = _compute_overall(latest)
    latest = dict(latest)
    latest["overall_percent"] = percent
    latest["stage_index"] = idx
    return latest
