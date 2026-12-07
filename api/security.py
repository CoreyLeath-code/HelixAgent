"""Local, legacy shared-role and named-principal API authentication."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent.autonomy.models import AgentRun

_bearer = HTTPBearer(auto_error=False)
_digest = re.compile(r"[0-9a-f]{64}")
_subject = re.compile(r"[A-Za-z0-9._-]{1,64}")


@dataclass(frozen=True)
class Principal:
    subject: str
    operator: bool
    scoped: bool = False

    @property
    def owner(self) -> str | None:
        return self.subject if self.scoped else None

    @property
    def actor(self) -> str:
        return f"named:{self.subject}" if self.scoped else f"legacy:{self.subject}"

    def namespace(self, key: str | None) -> str | None:
        if key is None or not self.scoped:
            return key
        # Slash cannot occur in externally supplied Idempotency-Key values.
        return f"/named/{self.subject}/{key}"

    def can_access(self, run: AgentRun) -> bool:
        if self.scoped:
            return self.operator or run.owner == self.subject
        # Downgrading to shared credentials must not expose named-principal data.
        return run.owner is None


def _configuration_error():
    return HTTPException(status_code=503, detail="API security configuration invalid")


def _named_credentials() -> list[tuple[Principal, str]]:
    try:
        raw = os.getenv("HELIXAGENT_PRINCIPALS_JSON", "")
        if len(raw) > 32768:
            raise ValueError("Configuration too large")
        rows = json.loads(raw)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
            raise ValueError("Invalid principal list")
        result = []
        subjects = set()
        digests = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"subject", "role", "sha256"}:
                raise ValueError("Invalid principal")
            subject, role, digest = row["subject"], row["role"], row["sha256"]
            if (
                not isinstance(subject, str) or not _subject.fullmatch(subject)
                or role not in ("client", "operator")
                or not isinstance(digest, str) or not _digest.fullmatch(digest)
                or subject in subjects or digest in digests
            ):
                raise ValueError("Invalid or duplicate principal")
            subjects.add(subject)
            digests.add(digest)
            result.append((Principal(subject, role == "operator", True), digest))
        if not any(principal.operator for principal, _ in result):
            raise ValueError("At least one operator required")
        return result
    except (ValueError, TypeError, RecursionError) as exc:
        raise _configuration_error() from exc


def _authorize(credentials: HTTPAuthorizationCredentials | None, *, operator: bool) -> Principal:
    mode = os.getenv("HELIXAGENT_API_MODE", "local")
    if mode == "local":
        return Principal("local", True)
    if mode == "scoped":
        entries = _named_credentials()
    elif mode == "protected":
        client = os.getenv("HELIXAGENT_CLIENT_KEY_SHA256", "")
        admin = os.getenv("HELIXAGENT_OPERATOR_KEY_SHA256", "")
        if (
            not _digest.fullmatch(client) or not _digest.fullmatch(admin)
            or hmac.compare_digest(client, admin)
        ):
            raise _configuration_error()
        entries = [(Principal("client", False), client), (Principal("operator", True), admin)]
    else:
        raise _configuration_error()
    if credentials is None:
        raise HTTPException(
            status_code=401, detail="Bearer authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    actual = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    matched = None
    for principal, digest in entries:
        if hmac.compare_digest(actual, digest):
            matched = principal
    if matched is None:
        raise HTTPException(
            status_code=401, detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if operator and not matched.operator:
        raise HTTPException(status_code=403, detail="Operator permission required")
    return matched


def require_run_access(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    return _authorize(credentials, operator=False)


def require_operator(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    return _authorize(credentials, operator=True)


def require_metrics_access(
    principal: Principal = Depends(require_run_access),
) -> Principal:
    if principal.scoped and not principal.operator:
        raise HTTPException(status_code=403, detail="Operator permission required")
    return principal
