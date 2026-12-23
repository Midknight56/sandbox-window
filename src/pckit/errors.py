"""Errors of the Partner Central agent door and of the kit."""
from __future__ import annotations

from typing import Any


class PcError(Exception):
    """Base error. `code` is the JSON-RPC code or a short word, `raw` is what the service sent."""

    def __init__(self, code: Any, message: str = "", raw: Any = None):
        super().__init__(f"[{code}] {message}" if code is not None else message)
        self.code = code
        self.message = message
        self.raw = raw


class _Coded(PcError):
    CODE: Any = None

    def __init__(self, message: str = "", raw: Any = None, code: Any = None):
        super().__init__(self.CODE if code is None else code, message, raw)


class AuthFailed(_Coded):
    CODE = -32001


class ToolPermissionDenied(_Coded):
    CODE = -31004


class AccessDenied(_Coded):
    CODE = -32002


class LimitExceeded(_Coded):
    CODE = -32004


class NotFound(_Coded):
    CODE = -30001


class InvalidRequest(_Coded):
    CODE = -32600


class InternalError(_Coded):
    CODE = -32603


class ApprovalExpired(_Coded):
    CODE = "approval_expired"


class ReplyShapeUnknown(_Coded):
    CODE = "reply_shape_unknown"


_BY_CODE = {
    cls.CODE: cls
    for cls in (AuthFailed, ToolPermissionDenied, AccessDenied, LimitExceeded, NotFound,
                InvalidRequest, InternalError)
}


def from_jsonrpc(error: dict) -> PcError:
    """Turn the `error` member of a JSON-RPC answer into the matching error."""
    code = error.get("code")
    message = str(error.get("message", ""))
    cls = _BY_CODE.get(code)
    if cls is None:
        return PcError(code, message, error)
    return cls(message, error)
