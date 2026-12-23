import json

import pytest

from pckit import redact


def test_mask_account():
    assert redact.mask_account("444455556666") == "4444\u2022\u2022\u2022\u20226666"


def test_mask_account_needs_12_digits():
    import pytest
    with pytest.raises(ValueError):
        redact.mask_account("123")


def test_mask_text_masks_every_run():
    out = redact.mask_text("a 444455556666 b 111122223333")
    assert "444455556666" not in out and "111122223333" not in out


def test_scrub_replaces_accounts_with_stable_fakes():
    ids = redact.IdMap()
    a = redact.scrub({"x": "acct 444455556666", "y": ["444455556666", "111122223333"]}, ids)
    assert "444455556666" not in json.dumps(a) and "111122223333" not in json.dumps(a)
    again = redact.scrub({"z": "444455556666"}, ids)
    assert again["z"] == a["y"][0]
    assert a["y"][0] != a["y"][1]
    assert len(a["y"][0]) == 12 and a["y"][0].isdigit()


def test_idmap_survives_a_restart(tmp_path):
    path = tmp_path / "idmap.json"
    first = redact.IdMap(path)
    one = redact.scrub("444455556666", first)
    first.save()
    second = redact.IdMap(path)
    assert redact.scrub("444455556666", second) == one


def test_fake_ids_never_look_like_the_real_one():
    ids = redact.IdMap()
    fake = redact.scrub("444455556666", ids)
    assert fake != "444455556666"


def test_scrub_replaces_emails():
    ids = redact.IdMap()
    out = redact.scrub({"a": "mail jo@corp.io please", "b": "jo@corp.io", "c": "kim@corp.io"}, ids)
    assert "corp.io" not in json.dumps(out)
    assert out["b"] == "user1@example.com"
    assert "user1@example.com" in out["a"]
    assert out["c"] == "user2@example.com"


def test_scrub_keeps_example_addresses():
    assert redact.scrub("buyer@example.com", redact.IdMap()) == "buyer@example.com"


def test_scrub_drops_credential_keys():
    out = redact.scrub({"aws_secret_access_key": "s", "Authorization": "a", "SecretAccessKey": "b",
                        "password": "p", "keep": "ok"}, redact.IdMap())
    assert out["aws_secret_access_key"] == "<removed>"
    assert out["Authorization"] == "<removed>"
    assert out["SecretAccessKey"] == "<removed>"
    assert out["password"] == "<removed>"
    assert out["keep"] == "ok"


def test_scrub_keeps_ordinary_ids_and_tokens():
    out = redact.scrub({"sessionId": "session-1", "NextToken": "n", "ClientToken": "c"}, redact.IdMap())
    assert out == {"sessionId": "session-1", "NextToken": "n", "ClientToken": "c"}


def test_scrub_removes_signing_text():
    out = redact.scrub("Credential=AKIAFAKEFAKEFAKE0000/2026 Signature=abc123 key AKIAFAKEFAKEFAKE0000", redact.IdMap())
    assert "AKIA" not in out and "abc123" not in out


def test_scrub_does_not_change_the_input():
    data = {"x": ["444455556666"]}
    redact.scrub(data, redact.IdMap())
    assert data == {"x": ["444455556666"]}


def test_scrub_passes_numbers_and_none():
    assert redact.scrub({"n": 5, "f": 1.5, "b": True, "z": None}, redact.IdMap()) == {"n": 5, "f": 1.5, "b": True, "z": None}


# ---- the mask also catches account numbers written in groups of four
DOTS = "\u2022\u2022\u2022\u2022"


def test_grouped_with_dashes_is_masked():
    assert redact.mask_text("account 4444-5555-6666 ok") == f"account 4444{DOTS}6666 ok"


def test_grouped_with_spaces_is_masked():
    assert redact.mask_text("account 4444 5555 6666 ok") == f"account 4444{DOTS}6666 ok"


def test_grouped_inside_an_arn_or_a_sentence_end():
    assert redact.mask_text("owner 4444-5555-6666.") == f"owner 4444{DOTS}6666."
    assert redact.mask_text("(4444 5555 6666)") == f"(4444{DOTS}6666)"
    assert redact.mask_text("a,4444-5555-6666,b") == f"a,4444{DOTS}6666,b"


@pytest.mark.parametrize("text", [
    "2026-12-22", "2026-12-22T04:33:36Z", "2026 12 22", "due 2027-01-08 00:00",
    "O16579374", "O444455556666", "engi-0123456789abc", "eng-1elu6gkzfbi3mr", "ra-0000000000123", "alloc-a1b2c3d4e5f6g",
    "sha256:3f5a1234abcd5678ef901234abcd5678ef901234abcd5678ef901234abcd5678",
    "550e8400-e29b-41d4-a716-446655440000", "12345678-1234-5678-9012-123456789012",
    "$1,234.56", "$444455556666", "444455556666.50", "1,000,000.00", "USD 5000.00",
    "4444-5555-6666-7777", "4444 5555 6666 7777", "0000 4444 5555 6666",
    "1234567890123", "12345678901", "+1 202 555 0143", "session-001eea43-1b0f-4883-b39f-00c9a327ccff",
])
def test_things_that_are_not_account_numbers_are_left_alone(text):
    assert redact.mask_text(text) == text


def test_a_run_inside_a_longer_word_is_left_alone():
    assert redact.mask_text("abc444455556666def") == "abc444455556666def"


def test_scrub_replaces_grouped_accounts_with_the_same_fake_as_the_plain_form():
    ids = redact.IdMap()
    plain = redact.scrub("444455556666", ids)
    assert redact.scrub("4444-5555-6666", ids) == plain
    assert redact.scrub("4444 5555 6666", ids) == plain
    assert "4444" not in plain


def test_mask_obj_masks_every_string_and_keeps_the_shape():
    obj = {"a": "acct 444455556666", "b": ["4444-5555-6666", {"c": "x 4444 5555 6666"}], "n": 5, "d": "2026-12-22"}
    out = redact.mask_obj(obj)
    assert out == {"a": f"acct 4444{DOTS}6666", "b": [f"4444{DOTS}6666", {"c": f"x 4444{DOTS}6666"}], "n": 5, "d": "2026-12-22"}
    assert obj["a"] == "acct 444455556666"
