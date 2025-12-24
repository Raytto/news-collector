from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any, Optional

import requests
import smtplib
import subprocess
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from email.header import Header
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from . import db
import progress_state
from .domain.weekday import coerce as weekday_coerce

FEISHU_CHAT_MAX_PAGE_SIZE = 100  # Per Feishu docs, current hard limit is 100
RESOURCE_TYPES = {"pipeline_class", "evaluator", "writer_type"}
INFO_SEARCH_FIELD_ALLOWLIST = {
    "title",
    "link",
    "detail",
    "ai_summary",
    "ai_summary_long",
    "ai_comment",
    "ai_key_concepts",
}
DEFAULT_INFO_SEARCH_FIELDS = ("title", "link")


class PipelineBase(BaseModel):
    # Name can be empty or duplicated; keep optional
    name: str | None = None
    enabled: int = Field(1, ge=0, le=1)
    description: str | None = None
    pipeline_class_id: Optional[int] = None
    evaluator_key: Optional[str] = None
    debug_enabled: Optional[int] = Field(None, ge=0, le=1)
    # 允许运行的星期（1=周一…7=周日）；None 表示不限制
    weekdays_json: Optional[list[int]] = None

    @field_validator("weekdays_json", mode="before")
    @classmethod
    def _coerce_weekdays(cls, v):  # type: ignore[override]
        # Transition-friendly: accept JSON string / CSV / list; normalize via domain helper
        return weekday_coerce(v)


class PipelineFilters(BaseModel):
    all_categories: int = 1
    categories_json: list[str] | None = None
    all_src: int = 1
    include_src_json: list[str] | None = None


class PipelineWriter(BaseModel):
    type: str
    hours: int = 24
    weights_json: dict[str, Any] | None = None
    bonus_json: dict[str, Any] | None = None
    limit_per_category: dict[str, int] | int | None = None
    per_source_cap: int | None = None


class DeliveryEmail(BaseModel):
    kind: str = "email"
    email: str
    subject_tpl: str = ""


class DeliveryFeishu(BaseModel):
    kind: str = "feishu"
    app_id: str
    app_secret: str
    to_all_chat: int = 0
    chat_id: str | None = None
    title_tpl: str | None = None
    to_all: int = 0
    content_json: dict[str, Any] | None = None


class FeishuChatRequest(BaseModel):
    app_id: str
    app_secret: str


class PipelinePayload(BaseModel):
    pipeline: PipelineBase
    filters: PipelineFilters | None = None
    writer: PipelineWriter | None = None
    delivery: DeliveryEmail | DeliveryFeishu | None = None


class PipelineClassPayload(BaseModel):
    key: str
    label_zh: str
    description: Optional[str] = None
    enabled: int = Field(1, ge=0, le=1)
    categories: list[str] = Field(default_factory=list)
    evaluators: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    visibility: str = "public"
    whitelist_user_ids: list[int] = Field(default_factory=list)

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: str) -> str:  # type: ignore[override]
        return _normalize_visibility_value(v)


class PipelineClassUpdatePayload(BaseModel):
    key: Optional[str] = None
    label_zh: Optional[str] = None
    description: Optional[str] = None
    enabled: Optional[int] = Field(None, ge=0, le=1)
    categories: Optional[list[str]] = None
    evaluators: Optional[list[str]] = None
    writers: Optional[list[str]] = None
    visibility: Optional[str] = None
    whitelist_user_ids: Optional[list[int]] = None

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: Optional[str]) -> Optional[str]:  # type: ignore[override]
        if v is None:
            return None
        return _normalize_visibility_value(v)


class CategoryPayload(BaseModel):
    key: str
    label_zh: str
    enabled: int = Field(1, ge=0, le=1)
    allow_parallel: int = Field(1, ge=0, le=1)


class CategoryUpdatePayload(BaseModel):
    key: Optional[str] = None
    label_zh: Optional[str] = None
    enabled: Optional[int] = Field(None, ge=0, le=1)
    allow_parallel: Optional[int] = Field(None, ge=0, le=1)


class SourcePayload(BaseModel):
    key: str
    label_zh: str
    enabled: int = Field(1, ge=0, le=1)
    category_key: str
    script_path: str
    addresses: list[str] = Field(default_factory=list)


class SourceUpdatePayload(BaseModel):
    key: Optional[str] = None
    label_zh: Optional[str] = None
    enabled: Optional[int] = Field(None, ge=0, le=1)
    category_key: Optional[str] = None
    script_path: Optional[str] = None
    addresses: Optional[list[str]] = None


class AiMetricPayload(BaseModel):
    key: str
    label_zh: str
    rate_guide_zh: Optional[str] = None
    default_weight: Optional[float] = None
    sort_order: int = 0
    active: int = Field(1, ge=0, le=1)


class AiMetricUpdatePayload(BaseModel):
    label_zh: Optional[str] = None
    rate_guide_zh: Optional[str] = None
    default_weight: Optional[float] = None
    sort_order: Optional[int] = None
    active: Optional[int] = Field(None, ge=0, le=1)


class EvaluatorPayload(BaseModel):
    key: str
    label_zh: str
    description: Optional[str] = None
    prompt: Optional[str] = None
    active: int = Field(1, ge=0, le=1)
    metrics: list[str] = Field(default_factory=list)
    visibility: str = "public"
    whitelist_user_ids: list[int] = Field(default_factory=list)

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: str) -> str:  # type: ignore[override]
        return _normalize_visibility_value(v)


class EvaluatorUpdatePayload(BaseModel):
    label_zh: Optional[str] = None
    description: Optional[str] = None
    prompt: Optional[str] = None
    active: Optional[int] = Field(None, ge=0, le=1)
    metrics: Optional[list[str]] = None
    visibility: Optional[str] = None
    whitelist_user_ids: Optional[list[int]] = None

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: Optional[str]) -> Optional[str]:  # type: ignore[override]
        if v is None:
            return None
        return _normalize_visibility_value(v)


app = FastAPI(title="情报鸭 API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _init() -> None:
    db.ensure_db()


# -------------------- Auth Config --------------------

def _get_env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


AUTH_SESSION_DAYS = int(os.getenv("AUTH_SESSION_DAYS", "30") or 30)
AUTH_CODE_TTL_MINUTES = int(os.getenv("AUTH_CODE_TTL_MINUTES", "10") or 10)
AUTH_CODE_LENGTH = int(os.getenv("AUTH_CODE_LENGTH", "4") or 4)
AUTH_CODE_COOLDOWN_SECONDS = int(os.getenv("AUTH_CODE_COOLDOWN_SECONDS", "60") or 60)
AUTH_CODE_MAX_ATTEMPTS = int(os.getenv("AUTH_CODE_MAX_ATTEMPTS", "5") or 5)
AUTH_HOURLY_PER_EMAIL = int(os.getenv("AUTH_HOURLY_PER_EMAIL", "5") or 5)
AUTH_DAILY_PER_EMAIL = int(os.getenv("AUTH_DAILY_PER_EMAIL", "20") or 20)
AUTH_HOURLY_PER_IP = int(os.getenv("AUTH_HOURLY_PER_IP", "30") or 30)
AUTH_CODE_PEPPER = os.getenv("AUTH_CODE_PEPPER") or "dev-pepper-unsafe"
AUTH_COOKIE_SECURE = _get_env_bool("AUTH_COOKIE_SECURE", False)  # Default off for local dev

# SMTP + mail settings (align with deliver/mail_deliver.py)
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "0") or 0)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASS = os.getenv("SMTP_PASS", "").strip()
SMTP_USE_SSL = _get_env_bool("SMTP_USE_SSL", False)
SMTP_USE_TLS = _get_env_bool("SMTP_USE_TLS", False)
MAIL_FROM = os.getenv("MAIL_FROM", "noreply@email.pangruitao.com").strip() or "noreply@email.pangruitao.com"
MAIL_SUBJECT_PREFIX = os.getenv("MAIL_SUBJECT_PREFIX", "[情报鸭]").strip() or "[情报鸭]"
MANUAL_PUSH_COOLDOWN_SECONDS = int(os.getenv("MANUAL_PUSH_COOLDOWN_SECONDS", "10") or 10)
MANUAL_PUSH_DAILY_LIMIT = int(os.getenv("MANUAL_PUSH_DAILY_LIMIT", "20") or 20)

ROOT_DIR = Path(__file__).resolve().parents[1]
PIPELINE_RUNNER = ROOT_DIR / "news-collector" / "write-deliver-pipeline" / "pipeline_runner.py"
PYTHON_BIN = os.getenv("PYTHON") or sys.executable or "python3"
PROGRESS_FILE = ROOT_DIR / "data" / "pipeline_progress.json"

SIGNUP_DEFAULT_METRIC_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("timeliness", 0.2),
    ("quality", 0.2),
    ("insight", 0.2),
    ("depth", 0.2),
    ("novelty", 0.2),
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_expires(days: int) -> str:
    # SQLite expects local time strings or ISO; we keep UTC ISO
    return (_utc_now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _mask_email(email: str) -> str:
    try:
        name, host = email.split("@", 1)
        masked = (name[:1] + "***") if name else "***"
        return f"{masked}@{host}"
    except Exception:
        return "***"


def _parse_sqlite_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(value, fmt)
        except Exception:
            continue
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return None


def _set_session_cookie(resp: Response, sid: str) -> None:
    # 30 days by default
    max_age = AUTH_SESSION_DAYS * 24 * 3600
    resp.set_cookie(
        key="sid",
        value=sid,
        max_age=max_age,
        httponly=True,
        secure=AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(resp: Response) -> None:
    resp.delete_cookie(key="sid", path="/")


def _seed_default_pipelines_for_user(conn: sqlite3.Connection, *, user_id: int, user_email: str) -> None:
    """Create default pipelines for a newly registered user."""
    existing = db.fetch_pipeline_list_by_owner(conn, user_id)
    if existing:
        return

    normalized_email = (user_email or "").strip().lower()
    if not normalized_email:
        return

    metric_weights = [{"key": key, "weight": weight, "enabled": 1} for key, weight in SIGNUP_DEFAULT_METRIC_WEIGHTS]

    def _build_payload(name: str, hours: int, weekdays: list[int], limit_default: int) -> dict:
        allowed_days = sorted({int(day) for day in weekdays if 1 <= int(day) <= 7})
        return {
            "pipeline": {
                "name": name,
                "enabled": 1,
                "weekdays_json": allowed_days or None,
            },
            "filters": {
                "all_categories": 1,
                "categories_json": None,
                "all_src": 1,
                "include_src_json": None,
            },
            "writer": {
                "type": "info_html",
                "hours": max(1, int(hours)),
                "limit_per_category": {"default": int(limit_default)},
                "metric_weights": [mw.copy() for mw in metric_weights],
                "bonus_json": db.DEFAULT_SOURCE_BONUS.copy(),
                "per_source_cap": 3,
            },
            "delivery": {
                "kind": "email",
                "email": normalized_email,
                "subject_tpl": name,
            },
        }

    defaults = [
        _build_payload("星期二至星期五的24小时咨询", 24, [2, 3, 4, 5], 5),
        _build_payload("每周一的72小时咨询", 72, [1], 8),
    ]

    for payload in defaults:
        db.create_or_update_pipeline(conn, payload, owner_user_id=user_id)


class AuthEmailPayload(BaseModel):
    email: str
    name: Optional[str] = None


class AuthVerifyPayload(BaseModel):
    email: str
    code: str
    name: Optional[str] = None


class MeResponse(BaseModel):
    id: int
    email: str
    name: str
    is_admin: int


def _normalize_visibility_value(raw: str | None) -> str:
    text = (raw or "").strip().lower()
    if text in {"restricted", "private", "limit", "limited"}:
        return "restricted"
    return "public"


class VisibilityRulePayload(BaseModel):
    resource_type: str
    resource_key: str
    visibility: str = "public"
    memo: Optional[str] = None
    whitelist_user_ids: list[int] = Field(default_factory=list)

    @field_validator("resource_type")
    @classmethod
    def _validate_resource_type(cls, v: str) -> str:  # type: ignore[override]
        val = (v or "").strip()
        if val not in RESOURCE_TYPES:
            raise ValueError("resource_type 无效")
        return val

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: str) -> str:  # type: ignore[override]
        return _normalize_visibility_value(v)


class VisibilityRuleUpdatePayload(BaseModel):
    visibility: Optional[str] = None
    memo: Optional[str] = None
    whitelist_user_ids: Optional[list[int]] = None

    @field_validator("visibility")
    @classmethod
    def _validate_visibility(cls, v: Optional[str]) -> Optional[str]:  # type: ignore[override]
        if v is None:
            return None
        return _normalize_visibility_value(v)


async def _require_user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return user


def _assert_resource_exists(conn: sqlite3.Connection, resource_type: str, resource_key: str) -> None:
    if resource_type == "pipeline_class":
        row = conn.execute("SELECT 1 FROM pipeline_classes WHERE key=?", (resource_key,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="管线类别不存在")
    elif resource_type == "evaluator":
        row = conn.execute("SELECT 1 FROM evaluators WHERE key=?", (resource_key,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="评估器不存在")
    elif resource_type == "writer_type":
        writer_types = db._known_writer_types(conn)  # type: ignore[attr-defined]
        if resource_key not in writer_types:
            raise HTTPException(status_code=404, detail="Writer 类型不存在")
    else:
        raise HTTPException(status_code=400, detail="resource_type 无效")


def _get_class_key_by_id(conn: sqlite3.Connection, class_id: Optional[int]) -> Optional[str]:
    if class_id is None:
        return None
    row = conn.execute("SELECT key FROM pipeline_classes WHERE id=?", (class_id,)).fetchone()
    if not row:
        return None
    return str(row[0])


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    # Public endpoints that should not require login
    if path == "/health" or path.startswith("/auth/") or path.startswith("/unsubscribe"):
        return await call_next(request)
    sid = request.cookies.get("sid")
    if not sid:
        return Response(status_code=401)
    token_hash = _sha256(sid)
    with db.get_conn() as conn:
        sess = db.get_session_with_user(conn, token_hash)
        if not sess:
            return Response(status_code=401)
        # Check revoked/expired
        if sess.get("revoked_at"):
            return Response(status_code=401)
        try:
            # Compare as strings via SQLite to avoid tz ambiguity
            expired = int(conn.execute("SELECT CASE WHEN ? <= CURRENT_TIMESTAMP THEN 1 ELSE 0 END", (sess["expires_at"],)).fetchone()[0])
        except Exception:
            expired = 1
        if expired:
            return Response(status_code=401)
        # If user is disabled, revoke session and reject
        user_obj = sess.get("user") or {}
        try:
            if int(user_obj.get("enabled", 0)) != 1:
                db.revoke_session(conn, sess["id"])  # end this session
                return Response(status_code=401)
        except Exception:
            pass
        # Sliding touch (within cap)
        db.touch_session(conn, sess["id"])  # best-effort
        request.state.user = user_obj
    response = await call_next(request)
    return response


# -------------------- Email helpers --------------------

def _try_send_via_smtp(msg: MIMEText, *, host: str, port: int, user: str = "", password: str = "",
                        use_ssl: bool = False, use_tls: bool = False) -> bool:
    try:
        if use_ssl:
            smtp = smtplib.SMTP_SSL(host, port or 465, timeout=15)
        else:
            smtp = smtplib.SMTP(host, port or 25, timeout=15)
        with smtp as s:
            s.ehlo_or_helo_if_needed()
            if use_tls and not use_ssl:
                s.starttls()
                s.ehlo()
            if user:
                s.login(user, password)
            s.sendmail(msg["From"], [addr.strip() for addr in (msg["To"] or "").split(",") if addr.strip()], msg.as_string())
        return True
    except Exception as exc:  # pragma: no cover - best-effort
        print(f"[WARN] SMTP 发送失败: {exc}")
        return False


def _try_send_via_sendmail(msg: MIMEText) -> bool:
    sendmail = "/usr/sbin/sendmail"
    if not os.path.exists(sendmail):
        return False
    try:
        verbose = str(os.getenv("MAIL_VERBOSE", "")).strip().lower() in {"1", "true", "yes", "on"}
        # Derive recipients from headers to make envelope rcpt explicit
        rcpts: list[str] = []
        for key in ("To", "Cc", "Bcc"):
            raw = (msg.get(key) or "").strip()
            if raw:
                rcpts.extend([a.strip() for a in raw.split(",") if a.strip()])
        cmd = [sendmail, "-oi", "-t"]
        if verbose:
            cmd.append("-v")
        cmd += ["-f", msg["From"]]
        cmd += rcpts
        proc = subprocess.run(
            cmd,
            input=msg.as_string().encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        if proc.stdout:
            try:
                print(proc.stdout.decode("utf-8", errors="ignore"))
            except Exception:
                pass
        return True
    except Exception as exc:  # pragma: no cover - best-effort
        print(f"[WARN] sendmail 调用失败: {exc}")
        return False


def _send_verification_email(to_email: str, code: str, purpose: str) -> bool:
    """Send verification code email.

    优先尝试 Resend，其次回退到 SMTP，再回退到本地 sendmail。
    这样即便 Resend 在当前网络环境中不可用，也尽可能保证验证码可达。
    """
    subject = f"{MAIL_SUBJECT_PREFIX} 验证码 {code}（10 分钟内有效）"
    purpose_text = "登录" if purpose == "login" else "注册"
    body = (
        f"您的{purpose_text}验证码为：{code}\n\n"
        "该验证码 10 分钟内有效，请尽快完成验证。\n"
        "如非本人操作，请忽略本邮件。\n"
        "—— 情报鸭团队"
    )

    sender = (os.getenv("RESEND_FROM") or MAIL_FROM).strip()
    verbose = str(os.getenv("MAIL_VERBOSE", "")).strip().lower() in {"1", "true", "yes", "on"}
    last_error: str | None = None

    # --- 1) Try Resend HTTP API ---
    resend_api = (os.getenv("RESEND_API_KEY") or "").strip()
    if resend_api:
        if verbose:
            print(f"[DEBUG] sending verification mail via Resend: from={sender} to={to_email} subject={subject}")
        try:
            url = "https://api.resend.com/emails"
            data = {
                "from": sender,
                "to": [to_email],
                "subject": subject,
                "text": body,
            }
            resp = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {resend_api}",
                    "Content-Type": "application/json",
                },
                json=data,
                timeout=20,
            )
            if resp.status_code // 100 == 2:
                msg_id = ""
                try:
                    msg_id = str((resp.json() or {}).get("id") or "")
                except Exception:
                    msg_id = ""
                if verbose:
                    print(f"[DEBUG] verification mail sent via Resend, id={msg_id}")
                return True
            last_error = f"Resend http {resp.status_code}: {resp.text[:200]}"
            print(f"[WARN] Resend 发送验证码失败: {last_error}")
        except Exception as exc:  # pragma: no cover - 外部 HTTP 依赖
            last_error = f"Resend 调用异常: {exc}"
            print(f"[WARN] {last_error}")
    else:
        last_error = "RESEND_API_KEY 未配置"
        print("[INFO] RESEND_API_KEY 未配置，改用 SMTP/sendmail 发送验证码")

    # 构造 MIME 邮件，供 SMTP / sendmail 共用
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = str(Header(subject, "utf-8"))
    msg["From"] = sender
    msg["To"] = to_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()

    # --- 2) Fallback: explicit SMTP (if configured) ---
    if SMTP_HOST:
        if verbose:
            print(
                f"[DEBUG] sending verification mail via SMTP: host={SMTP_HOST} port={SMTP_PORT} "
                f"use_ssl={SMTP_USE_SSL} use_tls={SMTP_USE_TLS}"
            )
        if _try_send_via_smtp(
            msg,
            host=SMTP_HOST,
            port=SMTP_PORT,
            user=SMTP_USER,
            password=SMTP_PASS,
            use_ssl=SMTP_USE_SSL,
            use_tls=SMTP_USE_TLS,
        ):
            return True
        last_error = (last_error or "") + " | SMTP 发送失败"

    # --- 3) Fallback: local sendmail (best-effort) ---
    if _try_send_via_sendmail(msg):
        return True

    print(f"[WARN] 验证码邮件发送失败，所有通道均不可用。last_error={last_error!r}")
    return False


def _send_verification_email_task(to_email: str, code: str, purpose: str) -> None:
    """Background task wrapper that logs result clearly.

    This makes it easier to diagnose why users don't receive codes
    (e.g., missing RESEND_API_KEY / RESEND_FROM).
    """
    masked = _mask_email(to_email)
    method = "Resend API"
    ok = _send_verification_email(to_email, code, purpose)
    if ok:
        print(f"[auth] email sent to {masked} via {method}")
    else:
        print(
            f"[WARN] email NOT sent to {masked}. Configure RESEND_API_KEY/RESEND_FROM."
        )


@app.get("/health")
def health() -> dict:
    return {"ok": True}


def _process_unsubscribe(email: str, pipeline_id: Optional[int], reason: Optional[str]) -> dict:
    addr = (email or "").strip().lower()
    if not addr or "@" not in addr:
        return {"ok": False, "error": "邮箱格式不正确"}

    pipeline_name: Optional[str] = None
    owner_name: Optional[str] = None
    owner_email: Optional[str] = None
    pid: Optional[int] = None

    with db.get_conn() as conn:
        if pipeline_id is not None:
            try:
                pid = int(pipeline_id)
            except Exception:
                pid = None
            if pid is not None:
                try:
                    info = db.fetch_pipeline(conn, pid)
                except Exception:
                    info = None
                if info and info.get("pipeline"):
                    p = info["pipeline"]
                    pipeline_name = p.get("name")
                    owner_id = p.get("owner_user_id")
                    if owner_id is not None:
                        try:
                            user = db.get_user_by_id(conn, int(owner_id))
                        except Exception:
                            user = None
                        if user:
                            owner_email = user.get("email")
                            owner_name = user.get("name") or owner_email
                    try:
                        # Disable the pipeline; unsubscribe no longer mutates delivery records
                        conn.execute("UPDATE pipelines SET enabled=0 WHERE id=?", (pid,))
                        conn.commit()
                    except Exception:
                        pass

    return {
        "ok": True,
        "email": addr,
        "pipeline_id": pid,
        "pipeline_name": pipeline_name,
        "owner_name": owner_name,
        "owner_email": owner_email,
    }


@app.get("/unsubscribe", response_class=HTMLResponse)
def http_unsubscribe(
    email: str = Query(..., description="收件人邮箱"),
    pipeline_id: Optional[int] = Query(None, description="可选：只退订某个管线"),
    reason: Optional[str] = Query(None, description="可选：退订原因"),
) -> HTMLResponse:
    result = _process_unsubscribe(email, pipeline_id, reason)
    if not result.get("ok"):
        return HTMLResponse("<h3>退订失败：邮箱格式不正确</h3>", status_code=400)

    manage_base = (os.getenv("FRONTEND_BASE_URL") or "/").strip()
    manage_url = (manage_base.rstrip("/") or "") + "/"
    creator = result.get("owner_name") or "创建者"
    pipeline_title = result.get("pipeline_name") or "该管线"
    email_safe = escape(result.get("email") or "")

    body = (
        "<div style='font:14px/1.6 -apple-system, BlinkMacSystemFont, "
        "\"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, \"PingFang SC\", sans-serif; "
        "max-width:720px;margin:24px auto;padding:0 12px;color:#334155'>"
        "<h2 style='margin:0 0 8px;'>退订成功</h2>"
        f"<p style='margin:6px 0;'>我们已收到 <strong>{email_safe}</strong> 的退订请求。</p>"
        f"<p style='margin:6px 0;'>已成功退订 “{escape(creator)}” 的管线 “{escape(pipeline_title)}”。</p>"
        "<p style='margin:6px 0;color:#64748b;'>如需重新订阅，可登录后在“我的推送”中恢复。</p>"
        f"<div style='margin:14px 0;'><a href='{escape(manage_url)}' "
        "style='display:inline-block;padding:10px 16px;border-radius:8px;background:#2563eb;"
        "color:#fff;text-decoration:none;font-weight:600;'>前往管理</a></div>"
        "</div>"
    )
    return HTMLResponse(body)


@app.get("/api/unsubscribe")
def api_unsubscribe(
    email: str = Query(..., description="收件人邮箱"),
    pipeline_id: Optional[int] = Query(None, description="可选：只退订某个管线"),
    reason: Optional[str] = Query(None, description="可选：退订原因"),
) -> dict:
    result = _process_unsubscribe(email, pipeline_id, reason)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "unsubscribe_failed")
    return result


@app.get("/me")
def me(user: dict = Depends(_require_user)) -> MeResponse:
    return MeResponse(**user)


@app.get("/me/visibility")
def me_visibility(user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        return db.list_visible_resources_for_user(conn, user)


# -------------------- Admin: Users --------------------

class UserUpdatePayload(BaseModel):
    name: Optional[str] = None
    is_admin: Optional[int] = Field(None, ge=0, le=1)
    enabled: Optional[int] = Field(None, ge=0, le=1)


@app.get("/admin/users")
def admin_list_users(
    q: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    user: dict = Depends(_require_user),
) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    offset = (page - 1) * page_size
    with db.get_conn() as conn:
        items = db.list_users(conn, offset=offset, limit=page_size, q=q)
        total = db.count_users(conn, q=q)
        return {"items": items, "total": total}


@app.get("/admin/users/{uid}")
def admin_user_detail(uid: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        info = db.get_user_by_id(conn, uid)
        if not info:
            raise HTTPException(status_code=404, detail="用户不存在")
        pipelines = db.fetch_pipeline_list_by_owner(conn, uid)
        return {"user": info, "pipelines": pipelines}


@app.patch("/admin/users/{uid}")
def admin_update_user(uid: int, payload: UserUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        existed = db.get_user_by_id(conn, uid)
        if not existed:
            raise HTTPException(status_code=404, detail="用户不存在")
        db.update_user(conn, uid, name=payload.name, is_admin=payload.is_admin, enabled=payload.enabled)
        # If disabled, revoke all active sessions immediately
        if payload.enabled is not None:
            try:
                if int(payload.enabled) != 1:
                    db.revoke_sessions_for_user(conn, uid)
            except Exception:
                pass
        updated = db.get_user_by_id(conn, uid)
        assert updated is not None
        return updated


@app.get("/admin/users/search")
def admin_search_users(
    q: str = Query(""),
    limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(_require_user),
) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        return {"items": db.search_users(conn, q, limit=limit)}


@app.get("/admin/visibility/rules")
def admin_list_visibility_rules(
    resource_type: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    user: dict = Depends(_require_user),
) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        return {"items": db.list_visibility_rules(conn, resource_type=resource_type, keyword=q)}


@app.post("/admin/visibility/rules", status_code=201)
def admin_create_visibility_rule(payload: VisibilityRulePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        _assert_resource_exists(conn, payload.resource_type, payload.resource_key)
        rid = db.set_visibility_rule(
            conn,
            payload.resource_type,
            payload.resource_key,
            visibility=payload.visibility,
            whitelist_user_ids=payload.whitelist_user_ids,
            memo=payload.memo,
            actor_user_id=int(user["id"]),
        )
        return {"id": rid, "rule": db.get_visibility_rule_by_id(conn, rid)}


@app.patch("/admin/visibility/rules/{rid}")
def admin_update_visibility_rule(rid: int, payload: VisibilityRuleUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        existing = db.get_visibility_rule_by_id(conn, rid)
        if not existing:
            raise HTTPException(status_code=404, detail="规则不存在")
        _assert_resource_exists(conn, existing["resource_type"], existing["resource_key"])
        db.set_visibility_rule(
            conn,
            existing["resource_type"],
            existing["resource_key"],
            visibility=payload.visibility if payload.visibility is not None else db._MISSING,  # type: ignore[attr-defined]
            whitelist_user_ids=payload.whitelist_user_ids if payload.whitelist_user_ids is not None else db._MISSING,  # type: ignore[attr-defined]
            memo=payload.memo if payload.memo is not None else db._MISSING,  # type: ignore[attr-defined]
            actor_user_id=int(user["id"]),
        )
        updated = db.get_visibility_rule_by_id(conn, rid)
        return {"id": rid, "rule": updated}


@app.delete("/admin/visibility/rules/{rid}")
def admin_delete_visibility_rule(rid: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        db.delete_visibility_rule(conn, rid)
        return {"ok": True}


@app.post("/auth/login/code")
def auth_login_code(payload: AuthEmailPayload, request: Request, background: BackgroundTasks) -> dict:
    email = (payload.email or "").strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="邮箱不能为空")
    with db.get_conn() as conn:
        existing = db.get_user_by_email(conn, email)
        if not existing:
            raise HTTPException(status_code=400, detail="邮箱不存在")
        # If user is disabled, block login attempts
        try:
            if int(existing.get("enabled", 0)) != 1:
                raise HTTPException(status_code=403, detail="此账号被禁用，请联系管理员")
        except Exception:
            pass
        # Rate limits
        ip = request.client.host if request.client else None
        if db.count_email_requests(conn, email=email, hours=1) >= AUTH_HOURLY_PER_EMAIL:
            raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        if db.count_email_requests(conn, email=email, hours=24) >= AUTH_DAILY_PER_EMAIL:
            raise HTTPException(status_code=429, detail="今日请求次数已达上限")
        if db.count_ip_requests(conn, ip=ip, hours=1) >= AUTH_HOURLY_PER_IP:
            raise HTTPException(status_code=429, detail="该 IP 请求过多")
        # Cooldown
        active = db.get_active_code(conn, email, "login")
        if active is not None:
            last_created = str(active["created_at"]) if active["created_at"] else None
            # Let SQLite compute diff
            if last_created:
                recent = int(
                    conn.execute(
                        "SELECT CASE WHEN datetime(?, ?||' seconds') > CURRENT_TIMESTAMP THEN 1 ELSE 0 END",
                        (last_created, AUTH_CODE_COOLDOWN_SECONDS),
                    ).fetchone()[0]
                )
                if recent:
                    raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        # Generate code and store hash
        code = "".join(secrets.choice("0123456789") for _ in range(max(4, AUTH_CODE_LENGTH)))
        code_hash = _sha256(code + AUTH_CODE_PEPPER)
        db.upsert_email_code(
            conn,
            email=email,
            purpose="login",
            code_hash=code_hash,
            ttl_seconds=AUTH_CODE_TTL_MINUTES * 60,
            max_attempts=AUTH_CODE_MAX_ATTEMPTS,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            user_id=int(existing["id"]),
        )
    # Send email asynchronously (best effort)
    masked = _mask_email(email)
    # Send synchronously so we can surface failure to client
    method = "Resend API"
    if _send_verification_email(email, code, "login"):
        print(f"[auth] login code sent to {masked} via {method}")
        return {"ok": True}
    else:
        print(f"[WARN] login code NOT sent to {masked}. Check RESEND_API_KEY/RESEND_FROM config.")
        raise HTTPException(status_code=502, detail="验证码发送失败，请稍后再试")


@app.post("/auth/signup/code")
def auth_signup_code(payload: AuthEmailPayload, request: Request, background: BackgroundTasks) -> dict:
    email = (payload.email or "").strip().lower()
    name = (payload.name or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="邮箱不能为空")
    if not name:
        raise HTTPException(status_code=400, detail="昵称不能为空")
    with db.get_conn() as conn:
        existing = db.get_user_by_email(conn, email)
        if existing:
            raise HTTPException(status_code=400, detail="邮箱已存在")
        ip = request.client.host if request.client else None
        if db.count_email_requests(conn, email=email, hours=1) >= AUTH_HOURLY_PER_EMAIL:
            raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        if db.count_email_requests(conn, email=email, hours=24) >= AUTH_DAILY_PER_EMAIL:
            raise HTTPException(status_code=429, detail="今日请求次数已达上限")
        if db.count_ip_requests(conn, ip=ip, hours=1) >= AUTH_HOURLY_PER_IP:
            raise HTTPException(status_code=429, detail="该 IP 请求过多")
        active = db.get_active_code(conn, email, "signup")
        if active is not None:
            last_created = str(active["created_at"]) if active["created_at"] else None
            if last_created:
                recent = int(
                    conn.execute(
                        "SELECT CASE WHEN datetime(?, ?||' seconds') > CURRENT_TIMESTAMP THEN 1 ELSE 0 END",
                        (last_created, AUTH_CODE_COOLDOWN_SECONDS),
                    ).fetchone()[0]
                )
                if recent:
                    raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        code = "".join(secrets.choice("0123456789") for _ in range(max(4, AUTH_CODE_LENGTH)))
        code_hash = _sha256(code + AUTH_CODE_PEPPER)
        db.upsert_email_code(
            conn,
            email=email,
            purpose="signup",
            code_hash=code_hash,
            ttl_seconds=AUTH_CODE_TTL_MINUTES * 60,
            max_attempts=AUTH_CODE_MAX_ATTEMPTS,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            user_id=None,
        )
    masked = _mask_email(email)
    method = "Resend API"
    if _send_verification_email(email, code, "signup"):
        print(f"[auth] signup code sent to {masked} via {method}")
        return {"ok": True}
    else:
        print(f"[WARN] signup code NOT sent to {masked}. Check RESEND_API_KEY/RESEND_FROM config.")
        raise HTTPException(status_code=502, detail="验证码发送失败，请稍后再试")


@app.post("/auth/login/verify")
def auth_login_verify(payload: AuthVerifyPayload, response: Response) -> dict:
    email = (payload.email or "").strip().lower()
    code = (payload.code or "").strip()
    if not email or not code:
        raise HTTPException(status_code=400, detail="参数错误")
    code_hash = _sha256(code + AUTH_CODE_PEPPER)
    with db.get_conn() as conn:
        ok, uid = db.verify_email_code(conn, email=email, purpose="login", input_hash=code_hash)
        if not ok:
            raise HTTPException(status_code=400, detail="验证码错误或已失效")
        user = db.get_user_by_email(conn, email)
        if not user:
            raise HTTPException(status_code=400, detail="邮箱不存在")
        # Check user enabled
        try:
            if int(user.get("enabled", 0)) != 1:
                raise HTTPException(status_code=403, detail="此账号被禁用，请联系管理员")
        except Exception:
            pass
        # Create session
        sid = secrets.token_hex(32)
        token_hash = _sha256(sid)
        db.create_session(
            conn,
            session_id=secrets.token_hex(16),
            user_id=int(user["id"]),
            token_hash=token_hash,
            expires_at=_fmt_expires(AUTH_SESSION_DAYS),
        )
        db.set_user_last_login(conn, int(user["id"]))
    _set_session_cookie(response, sid)
    return {"id": user["id"], "email": user["email"], "name": user["name"], "is_admin": user["is_admin"]}


@app.post("/auth/signup/verify")
def auth_signup_verify(payload: AuthVerifyPayload, response: Response) -> dict:
    email = (payload.email or "").strip().lower()
    code = (payload.code or "").strip()
    name = (payload.name or "").strip() or email
    if not email or not code:
        raise HTTPException(status_code=400, detail="参数错误")
    code_hash = _sha256(code + AUTH_CODE_PEPPER)
    created_new_user = False
    uid: Optional[int] = None
    with db.get_conn() as conn:
        ok, _ = db.verify_email_code(conn, email=email, purpose="signup", input_hash=code_hash)
        if not ok:
            raise HTTPException(status_code=400, detail="验证码错误或已失效")
        # Create user then session
        try:
            uid = db.create_user(conn, email=email, name=name, is_admin=0, verified=True)
            created_new_user = True
        except sqlite3.IntegrityError:
            # Race-condition: user was created in-between
            existing = db.get_user_by_email(conn, email)
            uid = int(existing["id"]) if existing else None
        if not uid:
            raise HTTPException(status_code=500, detail="创建用户失败")
        user = db.get_user_by_id(conn, int(uid))
        if created_new_user:
            _seed_default_pipelines_for_user(conn, user_id=int(uid), user_email=email)
        sid = secrets.token_hex(32)
        token_hash = _sha256(sid)
        db.create_session(
            conn,
            session_id=secrets.token_hex(16),
            user_id=int(uid),
            token_hash=token_hash,
            expires_at=_fmt_expires(AUTH_SESSION_DAYS),
        )
    _set_session_cookie(response, sid)
    return {"id": user["id"], "email": user["email"], "name": user["name"], "is_admin": user["is_admin"]}


@app.post("/auth/logout")
def auth_logout(response: Response, sid: Optional[str] = Cookie(default=None)) -> dict:
    if sid:
        token_hash = _sha256(sid)
        with db.get_conn() as conn:
            sess = db.get_session_with_user(conn, token_hash)
            if sess:
                db.revoke_session(conn, sess["id"])
    _clear_session_cookie(response)
    return {"ok": True}


@app.get("/options")
def options(user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        return db.fetch_options(conn, user=user)


@app.get("/pipeline-classes")
def list_pipeline_classes(user: dict = Depends(_require_user)) -> list[dict]:
    is_admin = int(user.get("is_admin", 0)) == 1
    with db.get_conn() as conn:
        return db.fetch_pipeline_classes(conn, include_whitelist=is_admin, user=user)


@app.post("/pipeline-classes", status_code=201)
def create_pipeline_class(payload: PipelineClassPayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            new_id = db.create_pipeline_class(conn, payload.model_dump(), actor_user_id=int(user["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="管线类别 key 已存在")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": new_id}


@app.put("/pipeline-classes/{cid}")
def update_pipeline_class(cid: int, payload: PipelineClassUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.update_pipeline_class(
                conn,
                cid,
                payload.model_dump(exclude_unset=True),
                actor_user_id=int(user["id"]),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="管线类别 key 已存在")
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"id": cid}


@app.delete("/pipeline-classes/{cid}")
def delete_pipeline_class(cid: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.delete_pipeline_class(conn, cid)
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"ok": True}


def _parse_weekday_string(value: str) -> list[int] | None:
    # Keep for compatibility; delegate to domain coerce
    return weekday_coerce(value)


@app.get("/categories")
def list_categories(user: dict = Depends(_require_user)) -> list[dict]:
    with db.get_conn() as conn:
        return db.fetch_categories(conn)


@app.post("/categories", status_code=201)
def create_category(payload: CategoryPayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            new_id = db.create_category(conn, payload.model_dump())
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="类别 key 已存在")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": new_id}


@app.put("/categories/{cid}")
def update_category(cid: int, payload: CategoryUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.update_category(conn, cid, payload.model_dump(exclude_unset=True))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="类别 key 已存在")
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到类别" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"id": cid}


@app.delete("/categories/{cid}")
def remove_category(cid: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.delete_category(conn, cid)
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到类别" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"ok": True}


@app.get("/sources")
def list_sources(user: dict = Depends(_require_user)) -> list[dict]:
    with db.get_conn() as conn:
        return db.fetch_sources(conn)


@app.post("/sources", status_code=201)
def create_source(payload: SourcePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            new_id = db.create_source(conn, payload.model_dump())
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="来源 key 已存在")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": new_id}


@app.put("/sources/{sid}")
def update_source(sid: int, payload: SourceUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.update_source(conn, sid, payload.model_dump(exclude_unset=True))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="来源 key 已存在")
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到来源" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"id": sid}


@app.delete("/sources/{sid}")
def remove_source(sid: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.delete_source(conn, sid)
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到来源" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"ok": True}


@app.get("/infos")
def list_infos(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    category: Optional[str] = None,
    source: Optional[str] = None,
    q: Optional[str] = None,
    search_fields: Optional[str] = Query(
        None,
        description="逗号分隔的字段列表：title,link,detail,ai_summary,ai_summary_long,ai_comment,ai_key_concepts",
    ),
    evaluator_key: Optional[str] = Query(None, description="按评估器过滤评分/评语"),
) -> dict:
    limit = page_size
    offset = (page - 1) * page_size

    def _parse_search_fields(raw: Optional[str]) -> list[str]:
        if not raw:
            return []
        values = []
        parts = raw.replace(";", ",").replace("|", ",").split(",")
        for part in parts:
            key = part.strip().lower()
            if key and key in INFO_SEARCH_FIELD_ALLOWLIST and key not in values:
                values.append(key)
        return values

    with db.get_conn() as conn:
        return db.fetch_info_list(
            conn,
            limit=limit,
            offset=offset,
            category=category,
            source=source,
            search=q,
            search_fields=_parse_search_fields(search_fields),
            evaluator_key=evaluator_key,
        )


@app.get("/infos/{info_id}")
def get_info_detail(info_id: int, user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        detail = db.fetch_info_detail(conn, info_id)
        if not detail:
            raise HTTPException(status_code=404, detail="资讯不存在")
        return detail


@app.get("/infos/{info_id}/ai_review")
def get_info_ai_review(
    info_id: int,
    evaluator_key: Optional[str] = Query(None, description="选择评估器，默认 news_evaluator"),
    user: dict = Depends(_require_user),
) -> dict:
    with db.get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM info WHERE id=?", (info_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="资讯不存在")
        review = db.fetch_info_ai_review(conn, info_id, evaluator_key=evaluator_key)
        return review


@app.get("/ai-metrics")
def list_ai_metrics(user: dict = Depends(_require_user)) -> list[dict]:
    with db.get_conn() as conn:
        return db.fetch_ai_metrics(conn)


@app.post("/ai-metrics", status_code=201)
def create_ai_metric(payload: AiMetricPayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            new_id = db.create_ai_metric(conn, payload.model_dump())
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="指标 key 已存在")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": new_id}


@app.put("/ai-metrics/{metric_id}")
def update_ai_metric(metric_id: int, payload: AiMetricUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.update_ai_metric(conn, metric_id, payload.model_dump(exclude_unset=True))
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到指标" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"id": metric_id}


@app.delete("/ai-metrics/{metric_id}")
def remove_ai_metric(metric_id: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.delete_ai_metric(conn, metric_id)
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到指标" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"ok": True}


@app.get("/evaluators")
def list_evaluators(user: dict = Depends(_require_user)) -> list[dict]:
    is_admin = int(user.get("is_admin", 0)) == 1
    with db.get_conn() as conn:
        return db.fetch_evaluators(conn, include_whitelist=is_admin, user=user)


@app.post("/evaluators", status_code=201)
def create_evaluator(payload: EvaluatorPayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            new_id = db.create_evaluator(conn, payload.model_dump(), actor_user_id=int(user["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="评估器 key 已存在")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": new_id}


@app.put("/evaluators/{evaluator_id}")
def update_evaluator(evaluator_id: int, payload: EvaluatorUpdatePayload, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.update_evaluator(
                conn,
                evaluator_id,
                payload.model_dump(exclude_unset=True),
                actor_user_id=int(user["id"]),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="评估器 key 已存在")
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到评估器" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"id": evaluator_id}


@app.delete("/evaluators/{evaluator_id}")
def remove_evaluator(evaluator_id: int, user: dict = Depends(_require_user)) -> dict:
    if int(user.get("is_admin", 0)) != 1:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    with db.get_conn() as conn:
        try:
            db.delete_evaluator(conn, evaluator_id)
        except ValueError as exc:
            message = str(exc)
            status = 404 if "未找到评估器" in message else 400
            raise HTTPException(status_code=status, detail=message)
        return {"ok": True}


@app.post("/feishu/chats")
def list_feishu_chats(payload: FeishuChatRequest) -> dict:
    app_id = payload.app_id.strip()
    app_secret = payload.app_secret.strip()
    if not app_id or not app_secret:
        raise HTTPException(status_code=400, detail="App ID 和 App Secret 不能为空")

    try:
        token_resp = requests.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": app_id, "app_secret": app_secret},
            timeout=10,
        )
        token_data = token_resp.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="无法访问飞书接口") from exc
    except ValueError as exc:  # pragma: no cover - defensive
        raise HTTPException(status_code=502, detail="飞书返回了无效的数据") from exc

    if token_resp.status_code != 200 or token_data.get("code") != 0:
        detail = token_data.get("msg") or "App ID 或 App Secret 校验失败"
        raise HTTPException(status_code=400, detail=detail)

    access_token = token_data.get("tenant_access_token")
    if not access_token:
        raise HTTPException(status_code=400, detail="未获取到飞书租户凭证")

    chats: list[dict[str, Any]] = []
    page_token: str | None = None
    headers = {"Authorization": f"Bearer {access_token}"}
    while True:
        params = {"page_size": FEISHU_CHAT_MAX_PAGE_SIZE}
        if page_token:
            params["page_token"] = page_token
        try:
            chat_resp = requests.get(
                "https://open.feishu.cn/open-apis/im/v1/chats",
                headers=headers,
                params=params,
                timeout=10,
            )
            chat_data = chat_resp.json()
        except requests.RequestException as exc:
            raise HTTPException(status_code=502, detail="获取群列表失败") from exc
        except ValueError as exc:  # pragma: no cover - defensive
            raise HTTPException(status_code=502, detail="飞书返回了无效的数据") from exc

        if chat_resp.status_code != 200 or chat_data.get("code"):
            detail = chat_data.get("msg") or "获取群列表失败"
            raise HTTPException(status_code=400, detail=detail)

        data = chat_data.get("data") or {}
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            chat_id = item.get("chat_id")
            if not chat_id:
                continue
            name = item.get("name") or item.get("chat_alias") or item.get("description") or chat_id
            description = item.get("description")
            member_count_raw = item.get("member_count")
            try:
                member_count: int | None = int(member_count_raw) if member_count_raw is not None else None
            except (TypeError, ValueError):
                member_count = None
            chats.append(
                {
                    "chat_id": chat_id,
                    "name": name,
                    "description": description if isinstance(description, str) else None,
                    "member_count": member_count,
                }
            )

        if not data.get("has_more"):
            break
        page_token = data.get("page_token")
        if not page_token:
            break

    unique: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for chat in chats:
        chat_id = chat.get("chat_id")
        if not chat_id or chat_id in seen_ids:
            continue
        seen_ids.add(chat_id)
        unique.append(chat)

    unique.sort(key=lambda item: ((item.get("name") or "")[:128].lower(), item.get("chat_id") or ""))

    return {"items": unique}


@app.get("/pipelines")
def list_pipelines(user: dict = Depends(_require_user)) -> list[dict]:
    with db.get_conn() as conn:
        items = db.fetch_pipeline_list(conn)
        if int(user.get("is_admin", 0)) == 1:
            return items
        uid = int(user["id"])
        class_rows = conn.execute("SELECT id, key FROM pipeline_classes").fetchall()
        class_map = {int(row["id"]): str(row["key"]) for row in class_rows}
        visible: list[dict] = []
        for it in items:
            if it.get("owner_user_id") != uid:
                continue
            cls_key = class_map.get(it.get("pipeline_class_id")) if it.get("pipeline_class_id") is not None else None
            if cls_key:
                allowed, _reason = db.can_access_resource(conn, "pipeline_class", cls_key, user)
                if not allowed:
                    continue
            visible.append(it)
        return visible


def _validate_manual_push(conn: sqlite3.Connection, uid: int) -> tuple[int, str]:
    """Return (current_count_today, today_str) or raise HTTPException on limit breach."""
    now = datetime.utcnow()
    today_str = now.strftime("%Y-%m-%d")
    state = db.get_user_push_state(conn, uid) or {}
    count_today = int(state.get("manual_push_count") or 0) if state.get("manual_push_date") == today_str else 0
    if count_today >= MANUAL_PUSH_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail=f"今日手动推送次数已达上限（{MANUAL_PUSH_DAILY_LIMIT}次）")
    last_at = _parse_sqlite_ts(state.get("manual_push_last_at"))
    if last_at is not None:
        delta = (now - last_at).total_seconds()
        if delta < MANUAL_PUSH_COOLDOWN_SECONDS:
            remaining = int(MANUAL_PUSH_COOLDOWN_SECONDS - delta) or 1
            raise HTTPException(status_code=429, detail=f"操作过于频繁，请 {remaining} 秒后再试")
    return count_today, today_str


def _start_pipeline_process(pid: int, *, run_id: str | None = None, pipeline_name: str | None = None) -> None:
    if not PIPELINE_RUNNER.exists():
        raise HTTPException(status_code=500, detail="未找到 pipeline_runner 脚本")
    cmd = [PYTHON_BIN, str(PIPELINE_RUNNER), "--id", str(pid), "--ignore-weekday"]
    env = os.environ.copy()
    env.setdefault("FORCE_RUN", "1")  # 覆盖周几限制
    if run_id:
        try:
            progress_state.init_run(PROGRESS_FILE, run_id, pid, pipeline_name)
        except Exception:
            pass
        env["PIPELINE_PROGRESS_FILE"] = str(PROGRESS_FILE)
        env["PIPELINE_PROGRESS_RUN_ID"] = run_id
        env["PIPELINE_PROGRESS_PIPELINE_ID"] = str(pid)
        if pipeline_name:
            env["PIPELINE_PROGRESS_PIPELINE_NAME"] = pipeline_name
    try:
        # Block until管线执行完成，确保前端的“立即推送”进度条与真实执行完成时刻一致
        subprocess.run(cmd, env=env, check=True)
        if run_id:
            try:
                progress_state.mark_status(PROGRESS_FILE, run_id, pid, "success")
            except Exception:
                pass
    except OSError as exc:
        if run_id:
            try:
                progress_state.mark_status(PROGRESS_FILE, run_id, pid, "failed", str(exc))
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"触发执行失败: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        if run_id:
            try:
                progress_state.mark_status(PROGRESS_FILE, run_id, pid, "failed", str(exc))
            except Exception:
                pass
        raise HTTPException(status_code=500, detail="触发执行失败") from exc


def _enforce_delivery_email_for_user(payload: dict, user: dict) -> None:
    """Non-admin pipelines are restricted to send email to the owner account."""
    try:
        if int(user.get("is_admin", 0)) == 1:
            return
    except Exception:
        return
    user_email = str(user.get("email") or "").strip()
    if not user_email:
        return
    delivery = payload.get("delivery")
    if not isinstance(delivery, dict):
        return
    raw_kind = str(delivery.get("kind") or "").strip().lower()
    kind = raw_kind or ("email" if "email" in delivery else None)
    if kind == "email":
        delivery["kind"] = "email"
        delivery["email"] = user_email


@app.get("/pipelines/{pid}")
def get_pipeline(pid: int, user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        result = db.fetch_pipeline(conn, pid)
        if not result:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        if int(user.get("is_admin", 0)) != 1:
            owner_id = (result.get("pipeline") or {}).get("owner_user_id")
            if owner_id is None or int(owner_id) != int(user["id"]):
                raise HTTPException(status_code=403, detail="无权访问该投递")
            class_id = (result.get("pipeline") or {}).get("pipeline_class_id")
            class_key = _get_class_key_by_id(conn, class_id)
            if class_key:
                allowed, _reason = db.can_access_resource(conn, "pipeline_class", class_key, user)
                if not allowed:
                    raise HTTPException(status_code=403, detail="无权访问该投递")
        return result


@app.post("/pipelines", status_code=201)
async def create_pipeline(payload: PipelinePayload, request: Request, user: dict = Depends(_require_user)) -> dict:
    raw_body = {}
    try:
        raw_body = await request.json()
    except Exception:
        pass
    with db.get_conn() as conn:
        owner_id = int(user["id"]) if int(user.get("is_admin", 0)) != 1 else int(user["id"])  # default to self
        result = payload.model_dump(exclude_unset=True)
        raw_weekdays = None
        raw_has_weekdays = False
        if isinstance(raw_body, dict):
            raw_pipeline = raw_body.get("pipeline")
            if isinstance(raw_pipeline, dict) and "weekdays_json" in raw_pipeline:
                raw_weekdays = raw_pipeline.get("weekdays_json")
                raw_has_weekdays = True
        if raw_has_weekdays:
            normalized = None
            if raw_weekdays is None:
                normalized = None
            else:
                if isinstance(raw_weekdays, (list, tuple)):
                    try:
                        normalized = [int(x) for x in raw_weekdays if 1 <= int(x) <= 7]
                    except Exception:
                        normalized = None
                elif isinstance(raw_weekdays, (bytes, bytearray)):
                    normalized = _parse_weekday_string(raw_weekdays.decode("utf-8", errors="ignore"))
                elif isinstance(raw_weekdays, str):
                    normalized = _parse_weekday_string(raw_weekdays)
        result_pipeline = result.setdefault("pipeline", {})
        result_pipeline["weekdays_json"] = normalized
    _enforce_delivery_email_for_user(result, user)
    try:
        new_id = db.create_or_update_pipeline(
            conn,
            result,
            owner_user_id=owner_id,
            current_user=user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": new_id}


@app.put("/pipelines/{pid}")
async def update_pipeline(pid: int, payload: PipelinePayload, request: Request, user: dict = Depends(_require_user)) -> dict:
    raw_body = {}
    try:
        raw_body = await request.json()
    except Exception:
        pass
    with db.get_conn() as conn:
        if _get_env_bool("DEBUG_PAYLOAD", False):
            try:
                p_dump = payload.pipeline.model_dump(exclude_unset=False) if payload.pipeline is not None else None
                print(f"[DEBUG] update_pipeline pid={pid} payload.pipeline={p_dump}; raw={raw_body}")
            except Exception as _e:
                print(f"[DEBUG] update_pipeline pid={pid} dump err={_e}; raw={raw_body}")
        existed = db.fetch_pipeline(conn, pid)
        if not existed:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        if int(user.get("is_admin", 0)) != 1:
            owner_id = (existed.get("pipeline") or {}).get("owner_user_id")
            if owner_id is None or int(owner_id) != int(user["id"]):
                raise HTTPException(status_code=403, detail="无权修改该投递")
        # exclude_unset 避免未在请求中出现的字段被重置为 None
        result = payload.model_dump(exclude_unset=True)
        if _get_env_bool("DEBUG_PAYLOAD", False):
            try:
                print(f"[DEBUG] update_pipeline pid={pid} model_dump_before_merge={result}")
            except Exception:
                pass
        # Ensure weekdays_json propagates even if excluded by Pydantic
        raw_weekdays = None
        raw_has_weekdays = False
        if isinstance(raw_body, dict):
            raw_pipeline = raw_body.get("pipeline")
            if isinstance(raw_pipeline, dict) and "weekdays_json" in raw_pipeline:
                raw_weekdays = raw_pipeline.get("weekdays_json")
                raw_has_weekdays = True
        if raw_has_weekdays:
            # Normalize various possible payload shapes into list[int] or None
            normalized_weekdays: list[int] | None
            if raw_weekdays is None:
                normalized_weekdays = None
            else:
                try:
                    if isinstance(raw_weekdays, (list, tuple)):
                        normalized_weekdays = [int(x) for x in raw_weekdays if 1 <= int(x) <= 7]
                    elif isinstance(raw_weekdays, (bytes, bytearray)):
                        s = raw_weekdays.decode("utf-8", errors="ignore")
                        normalized_weekdays = _parse_weekday_string(s)
                    elif isinstance(raw_weekdays, str):
                        normalized_weekdays = _parse_weekday_string(raw_weekdays)
                    else:
                        normalized_weekdays = None
                except Exception:
                    normalized_weekdays = None
            result_pipeline = result.setdefault("pipeline", {})
            result_pipeline["weekdays_json"] = normalized_weekdays
        _enforce_delivery_email_for_user(result, user)
        if _get_env_bool("DEBUG_PAYLOAD", False):
            try:
                print(f"[DEBUG] update_pipeline pid={pid} model_dump_after_merge={result}")
            except Exception:
                pass
        try:
            db.create_or_update_pipeline(conn, result, pid=pid, current_user=user)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": pid}


@app.post("/pipelines/{pid}/push", status_code=202)
def manual_push_pipeline(pid: int, user: dict = Depends(_require_user)) -> dict:
    uid = int(user["id"])
    with db.get_conn() as conn:
        existed = db.fetch_pipeline(conn, pid)
        if not existed:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        pipeline_obj = existed.get("pipeline") or {}
        owner_id = pipeline_obj.get("owner_user_id")
        if int(user.get("is_admin", 0)) != 1:
            if owner_id is None or int(owner_id) != uid:
                raise HTTPException(status_code=403, detail="无权操作该投递")
            class_key = _get_class_key_by_id(conn, pipeline_obj.get("pipeline_class_id"))
            if class_key:
                allowed, _reason = db.can_access_resource(conn, "pipeline_class", class_key, user)
                if not allowed:
                    raise HTTPException(status_code=403, detail="无权操作该投递")
        if not existed.get("writer"):
            raise HTTPException(status_code=400, detail="该推送缺少 writer 配置，无法执行")
        if not existed.get("delivery"):
            raise HTTPException(status_code=400, detail="该推送缺少投递配置，无法执行")
        count_today, today_str = _validate_manual_push(conn, uid)
    pipeline_obj = existed.get("pipeline") or {}
    run_id = f"{pid}-{int(datetime.utcnow().timestamp() * 1000)}-{secrets.token_hex(3)}"
    _start_pipeline_process(pid, run_id=run_id, pipeline_name=pipeline_obj.get("name"))
    with db.get_conn() as conn:
        db.update_user_push_state(conn, uid, count=count_today + 1, date_str=today_str)
    remaining = max(MANUAL_PUSH_DAILY_LIMIT - (count_today + 1), 0)
    return {
        "ok": True,
        "pipeline_id": pid,
        "count_today": count_today + 1,
        "remaining_today": remaining,
        "cooldown_seconds": MANUAL_PUSH_COOLDOWN_SECONDS,
        "run_id": run_id,
    }


@app.get("/pipelines/{pid}/progress")
def get_pipeline_progress(pid: int, run_id: str | None = Query(None), user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        existed = db.fetch_pipeline(conn, pid)
        if not existed:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        if int(user.get("is_admin", 0)) != 1:
            owner_id = (existed.get("pipeline") or {}).get("owner_user_id")
            if owner_id is None or int(owner_id) != int(user["id"]):
                raise HTTPException(status_code=403, detail="无权访问该投递")
            class_key = _get_class_key_by_id(conn, (existed.get("pipeline") or {}).get("pipeline_class_id"))
            if class_key:
                allowed, _reason = db.can_access_resource(conn, "pipeline_class", class_key, user)
                if not allowed:
                    raise HTTPException(status_code=403, detail="无权访问该投递")
    entry = progress_state.latest_for_pipeline(PROGRESS_FILE, pid, run_id)
    if not entry:
        return {"status": "idle"}
    return entry


@app.delete("/pipelines/{pid}")
def remove_pipeline(pid: int, user: dict = Depends(_require_user)) -> dict:
    with db.get_conn() as conn:
        existed = db.fetch_pipeline(conn, pid)
        if not existed:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        if int(user.get("is_admin", 0)) != 1:
            owner_id = (existed.get("pipeline") or {}).get("owner_user_id")
            if owner_id is None or int(owner_id) != int(user["id"]):
                raise HTTPException(status_code=403, detail="无权删除该投递")
            class_key = _get_class_key_by_id(conn, (existed.get("pipeline") or {}).get("pipeline_class_id"))
            if class_key:
                allowed, _reason = db.can_access_resource(conn, "pipeline_class", class_key, user)
                if not allowed:
                    raise HTTPException(status_code=403, detail="无权删除该投递")
        db.delete_pipeline(conn, pid)
        return {"ok": True}
