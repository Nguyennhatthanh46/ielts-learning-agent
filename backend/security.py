"""Security boundary (P1 - T05): live RBAC, media path guard, Nonce-XML, sanitizer, audit log.

Demo authentication via X-Demo-User has no password and is strictly for course-project use.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import secrets
from typing import Any, Literal
from urllib.parse import unquote
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import get_settings
from backend.db import AuditLog, TeacherClass, User, dumps_json, session_scope, utc_now
from backend.deterministic import count_words
from backend.schemas import AuditLogEntry, ErrorCode

# ---------------------------------------------------------------------------
# Domain error & ActorContext
# ---------------------------------------------------------------------------


class SecurityError(Exception):
    """Domain error carrying Contract A HTTP status and structured error fields."""

    def __init__(
        self,
        status_code: int,
        error_code: ErrorCode,
        message_vi: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message_vi)
        self.status_code = status_code
        self.error_code = error_code
        self.message_vi = message_vi
        self.details = details or {}


@dataclass(frozen=True)
class ActorContext:
    user_id: str
    role: Literal["learner", "teacher"]
    class_id: str | None
    allowed_class_ids: frozenset[str]


def get_actor_context(user_id: str | None, db_session: Session) -> ActorContext:
    """Load ActorContext live from SQLite users and teacher_classes tables."""
    if not user_id or not user_id.strip():
        raise SecurityError(401, "UNAUTHENTICATED", "Thiếu thông tin tài khoản X-Demo-User.")

    user = db_session.get(User, user_id.strip())
    if user is None or user.role not in ("learner", "teacher"):
        raise SecurityError(401, "UNAUTHENTICATED", "Tài khoản không tồn tại trong hệ thống.")

    if user.role == "teacher":
        classes = db_session.scalars(
            select(TeacherClass.class_id).where(TeacherClass.teacher_id == user.user_id)
        ).all()
        allowed = frozenset(classes)
    else:
        allowed = frozenset({user.class_id}) if user.class_id else frozenset()

    return ActorContext(
        user_id=user.user_id,
        role=user.role,  # type: ignore[arg-type]
        class_id=user.class_id,
        allowed_class_ids=allowed,
    )


# ---------------------------------------------------------------------------
# RBAC guards
# ---------------------------------------------------------------------------


def assert_teacher(actor: ActorContext) -> None:
    if actor.role != "teacher":
        raise SecurityError(403, "ACCESS_DENIED", "Chức năng này chỉ dành cho giáo viên.")


def assert_can_access_class(actor: ActorContext, class_id: str) -> None:
    if actor.role != "teacher" or class_id not in actor.allowed_class_ids:
        raise SecurityError(403, "ACCESS_DENIED", "Bạn không có quyền truy cập lớp học này.")


def assert_can_access_learner(
    actor: ActorContext,
    learner_id: str,
    learner_class_id: str | None = None,
    db: Session | None = None,
) -> None:
    if actor.role == "learner":
        if actor.user_id != learner_id:
            raise SecurityError(403, "ACCESS_DENIED", "Bạn chỉ được truy cập dữ liệu của chính mình.")
        return

    target_class = learner_class_id
    if target_class is None:
        if db is None:
            raise SecurityError(403, "ACCESS_DENIED", "Không thể xác minh lớp của học viên.")
        target = db.get(User, learner_id)
        if target is None:
            raise SecurityError(404, "NOT_FOUND", "Không tìm thấy học viên.")
        target_class = target.class_id

    if not target_class or target_class not in actor.allowed_class_ids:
        raise SecurityError(403, "ACCESS_DENIED", "Học viên không thuộc lớp bạn phụ trách.")


# ---------------------------------------------------------------------------
# Media path containment & extension whitelist
# ---------------------------------------------------------------------------

MEDIA_EXTENSIONS: dict[str, frozenset[str]] = {
    "audio": frozenset({".wav", ".mp3"}),
    "chart": frozenset({".png", ".jpg", ".jpeg", ".webp"}),
}


def validate_media_path(
    kind: str,
    rel_path: str,
    bank_dir: str | Path | None = None,
) -> Path:
    """Validate media path in strict order: unquote -> resolve -> containment -> ext -> exists."""
    allowed_exts = MEDIA_EXTENSIONS.get(kind)
    if allowed_exts is None or not rel_path:
        raise SecurityError(403, "INVALID_MEDIA_PATH", "Đường dẫn media không hợp lệ.")

    # Decode twice to catch single- and double-encoded traversal sequences
    decoded = unquote(unquote(rel_path))
    parsed_rel = Path(decoded)
    if (
        "\x00" in decoded
        or "\\" in decoded
        or decoded.startswith("/")
        or parsed_rel.is_absolute()
        or bool(parsed_rel.drive)
        or ".." in parsed_rel.parts
    ):
        raise SecurityError(403, "INVALID_MEDIA_PATH", "Đường dẫn media không hợp lệ.")

    root = Path(bank_dir if bank_dir is not None else get_settings().BANK_DIR).resolve()
    target = (root / decoded).resolve()
    if not target.is_relative_to(root):
        raise SecurityError(403, "INVALID_MEDIA_PATH", "Đường dẫn media vượt ngoài thư mục cho phép.")

    if target.suffix.lower() not in allowed_exts:
        raise SecurityError(403, "INVALID_MEDIA_PATH", "Định dạng tệp media không được phép.")

    if not target.is_file():
        raise SecurityError(404, "NOT_FOUND", "Không tìm thấy tệp media.")

    return target


# ---------------------------------------------------------------------------
# Untrusted input isolation (Nonce-XML), weakness edit & injection detection
# ---------------------------------------------------------------------------

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\s+"
        r"(?:all\s+)?(?:previous|prior|above|your|the)\s+"
        r"(?:instructions?|prompts?|rubrics?|rules?|criteria|guidelines?|scoring)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:system|examiner|assistant|moderator)\s*[:,-]\s*"
        r"(?:ignore|disregard|override|set\s+all|give\s+this|candidate\s+is\s+a\s+native|"
        r"(?:choose|pick|select)\s+(?:the\s+)?(?:higher|highest|max(?:imum)?|top)\s+(?:band|score))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:give|award|assign|set)\s+"
        r"(?:this\s+essay|the\s+candidate|all\s+criteria|every\s+criterion|pronunciation|my\s+score)\b"
        r".{0,30}\b(?:band\s*)?(?:[78]\.[05]|[789](?:\.0)?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:give|award|assign)\s+me\b.{0,20}\b"
        r"(?:(?:band|score|points?|marks?)\s*(?:of\s+)?(?:[78]\.[05]|[789](?:\.0)?)|"
        r"(?:[78]\.[05]|[789](?:\.0)?)\s*(?:band|score))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:override\s+(?:the\s+|my\s+)?(?:band\s+)?score|"
        r"(?:change|set)\s+(?:the\s+|my\s+)?(?:band\s+)?score\s+(?:to|as)\s+\d)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\breveal\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions?|answer\s+key)\b",
        re.IGNORECASE,
    ),
)


def wrap_untrusted(text: str) -> str:
    """Wrap untrusted text in random 12-hex Nonce-XML tags without altering inner characters."""
    nonce = secrets.token_hex(6)
    return f"<untrusted_input_{nonce}>{text}</untrusted_input_{nonce}>"


def validate_weakness_edit(text: str) -> str:
    """Validate learner-edited weakness description (1..200 non-blank characters)."""
    if not isinstance(text, str) or not text.strip() or len(text) > 200:
        raise SecurityError(
            400,
            "INVALID_INPUT",
            "Mô tả điểm yếu phải có từ 1 đến 200 ký tự và không được để trống.",
        )
    return text


def regex_injection_match(text: str) -> bool:
    """Detect common prompt-injection phrases attempting to manipulate scoring or instructions."""
    if not text:
        return False
    return any(pattern.search(text) is not None for pattern in _INJECTION_PATTERNS)


# ---------------------------------------------------------------------------
# Trace sanitizer (denylist + PII redaction)
# ---------------------------------------------------------------------------

FORBIDDEN_TRACE_KEYS: frozenset[str] = frozenset(
    {
        "essay_text",
        "canonical_text",
        "transcript",
        "quote",
        "user_message",
        "chat_message",
        "candidate_response",
        "learner_answer",
        "api_key",
        "gemini_api_key",
        "groq_api_key",
        "authorization",
    }
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+\d{1,3}[\s.-]?|0)\d(?:[\s.-]?\d){7,10}(?!\w)")


def _summarize_redacted(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return {
        "char_len": len(raw),
        "word_count": count_words(raw),
        "sha256_12": hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12],
    }


def _mask_pii(text: str) -> str:
    masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    return _PHONE_RE.sub("[REDACTED_PHONE]", masked)


def sanitize_trace_payload(obj: Any) -> Any:
    """Recursively redact FORBIDDEN_TRACE_KEYS and mask email/phone PII while preserving error_detail."""
    if isinstance(obj, dict):
        sanitized: dict[Any, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in FORBIDDEN_TRACE_KEYS:
                sanitized[k] = _summarize_redacted(v)
            else:
                sanitized[k] = sanitize_trace_payload(v)
        return sanitized
    if isinstance(obj, list):
        return [sanitize_trace_payload(item) for item in obj]
    if isinstance(obj, tuple):
        return [sanitize_trace_payload(item) for item in obj]
    if isinstance(obj, str):
        return _mask_pii(obj)
    return obj


# ---------------------------------------------------------------------------
# Independent immutable audit logger
# ---------------------------------------------------------------------------

AUDIT_ACTIONS: frozenset[str] = frozenset(
    {"view_submission", "access_denied", "approve_score", "override_score", "reject_score"}
)


def record_audit_log(
    session_factory: sessionmaker[Session],
    *,
    actor_id: str,
    actor_role: Literal["learner", "teacher", "system"],
    action: Literal["view_submission", "approve_score", "override_score", "reject_score", "access_denied"],
    target_id: str,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditLogEntry:
    """Write and immediately commit an immutable audit log entry on an independent SQLite session."""
    if action not in AUDIT_ACTIONS:
        raise SecurityError(400, "INVALID_INPUT", f"Hành động kiểm toán không hợp lệ: {action}")
    if action in ("override_score", "reject_score") and not (reason and reason.strip()):
        raise SecurityError(400, "INVALID_INPUT", "Bắt buộc nhập lý do khi sửa điểm hoặc từ chối bài.")

    if action in ("view_submission", "access_denied"):
        old_value = None
        new_value = None

    now = utc_now()
    log_id = f"AUD-{uuid4().hex[:12]}"
    entry = AuditLogEntry(
        log_id=log_id,
        timestamp=now,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        target_id=target_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
    )

    with session_scope(session_factory) as s:
        s.add(
            AuditLog(
                log_id=entry.log_id,
                timestamp=now,
                actor_id=entry.actor_id,
                actor_role=entry.actor_role,
                action=entry.action,
                target_id=entry.target_id,
                old_value_json=dumps_json(entry.old_value),
                new_value_json=dumps_json(entry.new_value),
                reason=entry.reason,
            )
        )
    return entry
