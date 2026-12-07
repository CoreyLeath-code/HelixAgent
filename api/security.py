"""Optional single-tenant API protection with separately scoped bearer credentials."""

from __future__ import annotations

import hashlib
import hmac
import os
import re

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)
_digest = re.compile(r"[0-9a-f]{64}")


def _authorize(credentials: HTTPAuthorizationCredentials | None, *, operator: bool) -> None:
    mode = os.getenv("HELIXAGENT_API_MODE", "local")
    if mode == "local":
        return
    client = os.getenv("HELIXAGENT_CLIENT_KEY_SHA256", "")
    admin = os.getenv("HELIXAGENT_OPERATOR_KEY_SHA256", "")
    if (
        mode != "protected"
        or not _digest.fullmatch(client)
        or not _digest.fullmatch(admin)
        or hmac.compare_digest(client, admin)
    ):
        raise HTTPException(status_code=503, detail="API security configuration invalid")
    if credentials is None:
        raise HTTPException(
            status_code=401, detail="Bearer authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    actual = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    is_client = hmac.compare_digest(actual, client)
    is_operator = hmac.compare_digest(actual, admin)
    if not (is_client or is_operator):
        raise HTTPException(
            status_code=401, detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if operator and not is_operator:
        raise HTTPException(status_code=403, detail="Operator permission required")


def require_run_access(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    _authorize(credentials, operator=False)


def require_operator(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    _authorize(credentials, operator=True)
