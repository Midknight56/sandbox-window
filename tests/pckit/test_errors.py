import pytest

from pckit import errors


@pytest.mark.parametrize("code,cls", [
    (-32001, errors.AuthFailed),
    (-31004, errors.ToolPermissionDenied),
    (-32002, errors.AccessDenied),
    (-32004, errors.LimitExceeded),
    (-30001, errors.NotFound),
    (-32600, errors.InvalidRequest),
    (-32603, errors.InternalError),
])
def test_from_jsonrpc_maps_codes(code, cls):
    err = errors.from_jsonrpc({"code": code, "message": "text", "data": {"a": 1}})
    assert type(err) is cls
    assert err.code == code
    assert err.message == "text"
    assert err.raw == {"code": code, "message": "text", "data": {"a": 1}}


def test_from_jsonrpc_unknown_code_is_plain_error():
    err = errors.from_jsonrpc({"code": -1, "message": "odd"})
    assert type(err) is errors.PcError
    assert err.code == -1


def test_from_jsonrpc_without_code():
    err = errors.from_jsonrpc({"message": "odd"})
    assert type(err) is errors.PcError
    assert err.code is None


def test_all_are_pc_errors():
    for cls in (errors.AuthFailed, errors.ToolPermissionDenied, errors.AccessDenied, errors.LimitExceeded,
                errors.NotFound, errors.InvalidRequest, errors.InternalError,
                errors.ApprovalExpired, errors.ReplyShapeUnknown):
        assert issubclass(cls, errors.PcError)


def test_message_in_str():
    err = errors.from_jsonrpc({"code": -32004, "message": "slow down"})
    assert "slow down" in str(err) and "-32004" in str(err)


def test_reply_shape_unknown_keeps_raw_text():
    err = errors.ReplyShapeUnknown("no approval block", raw="the raw text")
    assert err.raw == "the raw text"
    assert isinstance(err, Exception)


def test_approval_expired_message():
    err = errors.ApprovalExpired("session older than 48 hours")
    assert "48 hours" in str(err)
