#!/usr/bin/env bash
set -euo pipefail

# Run once: collect + AI evaluate, then execute pipelines with debug_enabled=1.

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python}"
ENV_NAME="news-collector"

# Timestamped logging (Asia/Shanghai) to log/<ts>-auto-debug-once-log.txt
TS="$(TZ='Asia/Shanghai' date '+%Y%m%d-%H%M%S')"
LOG_DIR="$ROOT_DIR/log"
LOG_FILE="$LOG_DIR/${TS}-auto-debug-once-log.txt"
mkdir -p "$LOG_DIR"
if command -v stdbuf >/dev/null 2>&1; then
  exec > >(stdbuf -oL -eL tee -a "$LOG_FILE") 2>&1
else
  exec > >(tee -a "$LOG_FILE") 2>&1
fi
echo "[INFO] Log file: $LOG_FILE"
export PYTHONUNBUFFERED=1

check_pipeline_config_debug() {
  local db_path="$ROOT_DIR/data/info.db"
  echo "[INFO] Checking pipeline DB configuration at $db_path (debug mode)" >&2
  "$PYTHON" - "$db_path" <<'PY'
import sqlite3
import sys
from pathlib import Path


def fail(msg: str, code: int = 1) -> None:
    print(f"[ERROR] {msg}", file=sys.stderr)
    sys.exit(code)

if len(sys.argv) < 2:
    fail("Missing DB path argument")

db_path = Path(sys.argv[1])
if not db_path.exists():
    fail(f"Pipeline database not found: {db_path}")

try:
    conn = sqlite3.connect(str(db_path))
except Exception as exc:
    fail(f"Failed to open pipeline database: {exc}")

with conn:
    cur = conn.cursor()
    required_tables = (
        "pipelines",
        "pipeline_filters",
        "pipeline_writers",
        "pipeline_deliveries_email",
        "pipeline_deliveries_feishu",
        "pipeline_writer_metric_weights",
        "ai_metrics",
        "info_ai_scores",
        "info_ai_review",
    )
    missing_tables = []
    for tbl in required_tables:
        row = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (tbl,),
        ).fetchone()
        if not row:
            missing_tables.append(tbl)
    if missing_tables:
        fail("Pipeline DB missing tables: " + ", ".join(missing_tables), code=2)

    cur.execute("PRAGMA table_info(pipeline_writers)")
    writer_cols = {row[1] for row in cur.fetchall()}
    required_writer_cols = ("limit_per_category", "per_source_cap")
    missing_writer_cols = [col for col in required_writer_cols if col not in writer_cols]
    if missing_writer_cols:
        fail("Pipeline writers table missing columns: " + ", ".join(missing_writer_cols), code=5)

    cur.execute("PRAGMA table_info(pipelines)")
    pipeline_cols = {row[1] for row in cur.fetchall()}
    if "debug_enabled" not in pipeline_cols:
        fail("Pipelines table missing debug_enabled column; run migrations before debug.", code=6)

    pipelines = cur.execute(
        "SELECT id, name FROM pipelines WHERE COALESCE(debug_enabled,0)=1 ORDER BY id"
    ).fetchall()
    if not pipelines:
        fail("No debug pipelines found; set debug_enabled=1 before running.", code=3)

    missing_configs: list[str] = []
    for pid, name in pipelines:
        has_writer = cur.execute(
            "SELECT 1 FROM pipeline_writers WHERE pipeline_id=?",
            (pid,),
        ).fetchone()
        if not has_writer:
            missing_configs.append(f"{name} (writer)")
            continue
        has_email = cur.execute(
            "SELECT 1 FROM pipeline_deliveries_email WHERE pipeline_id=?",
            (pid,),
        ).fetchone()
        has_feishu = cur.execute(
            "SELECT 1 FROM pipeline_deliveries_feishu WHERE pipeline_id=?",
            (pid,),
        ).fetchone()
        if not (has_email or has_feishu):
            missing_configs.append(f"{name} (delivery)")

    if missing_configs:
        print("[ERROR] Debug pipelines missing writer/delivery configuration:", file=sys.stderr)
        for item in missing_configs:
            print(f"  - {item}", file=sys.stderr)
        print("Import or configure pipelines before rerunning.", file=sys.stderr)
        sys.exit(4)

print("[INFO] Pipeline DB configuration for debug looks good.", file=sys.stderr)
PY
}

load_project_env() {
  if [ -f "$ROOT_DIR/.env" ]; then
    set -a
    # shellcheck source=/dev/null
    source "$ROOT_DIR/.env"
    set +a
  fi
}

activate_runtime() {
  local conda_env_path="${CONDA_ENV_PATH:-/root/anaconda3/envs/$ENV_NAME}"
  if ! command -v conda >/dev/null 2>&1; then
    for base in "$HOME/miniconda3" "$HOME/anaconda3" "/root/anaconda3" "/opt/conda"; do
      if [ -f "$base/etc/profile.d/conda.sh" ]; then
        # shellcheck source=/dev/null
        source "$base/etc/profile.d/conda.sh"
        break
      fi
    done
  fi
  if command -v conda >/dev/null 2>&1; then
    eval "$(conda shell.bash hook)"
    if [ -d "$conda_env_path" ] && conda activate "$conda_env_path" >/dev/null 2>&1; then
      local found
      found="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"
      if [ -n "$found" ]; then
        PYTHON="$found"
        export PYTHON
        echo "[INFO] Activated conda env: $conda_env_path" >&2
        return 0
      fi
    elif conda activate "$ENV_NAME" >/dev/null 2>&1; then
      local found
      found="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"
      if [ -n "$found" ]; then
        PYTHON="$found"
        export PYTHON
        echo "[INFO] Activated conda env: $ENV_NAME" >&2
        return 0
      fi
    fi
  fi

  if [ -f "$ROOT_DIR/.venv/bin/activate" ]; then
    # shellcheck source=/dev/null
    source "$ROOT_DIR/.venv/bin/activate"
    if [ -x "$ROOT_DIR/.venv/bin/python" ]; then
      PYTHON="$ROOT_DIR/.venv/bin/python"
      export PYTHON
      return 0
    fi
    local venv_py
    venv_py="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"
    if [ -n "$venv_py" ]; then
      PYTHON="$venv_py"
      export PYTHON
      return 0
    fi
  fi

  if command -v "$PYTHON" >/dev/null 2>&1; then
    export PYTHON
    return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    PYTHON="python3"
    export PYTHON
    return 0
  fi
  if command -v python >/dev/null 2>&1; then
    PYTHON="python"
    export PYTHON
    return 0
  fi

  echo "[ERROR] Unable to locate a Python interpreter; set PYTHON env var or install Python." >&2
  return 1
}

run_once() {
  if ! activate_runtime; then
    return 1
  fi
  load_project_env
  echo "[INFO] Using python interpreter: $PYTHON" >&2

  echo "[INFO] Applying AI metrics migration (idempotent)..." >&2
  $PYTHON "$ROOT_DIR/scripts/migrations/202510_ai_metrics_refactor.py" --db "$ROOT_DIR/data/info.db" || true
  echo "[INFO] Applying pipeline refactor migration (idempotent)..." >&2
  $PYTHON "$ROOT_DIR/scripts/migrations/pipeline_refactor.py" --db "$ROOT_DIR/data/info.db" || true

  check_pipeline_config_debug

  echo "[INFO] Running debug pipelines (collect→evaluate→write→deliver)..." >&2
  $PYTHON "$ROOT_DIR/news-collector/write-deliver-pipeline/pipeline_runner.py" --all --debug-only
}

run_once
