"""P6: give the agent a document through the AWS write-only bucket."""
import sys
import uuid

import _mcp
from _common import Probe, SANDBOX, call, exit_code, make_client, need_session, say

SOURCE_PRODUCT = "Sandbox Window"
BUCKET = "aws-partner-central-marketplace-ephemeral-writeonly-files"
FILENAME = "probe-note.txt"


def build_probe_note() -> str:
    return "\n".join([
        "Probe note for Harbour Loom (fictional).",
        "The buyer wants a hosted order desk tool.",
        "The buyer's budget owner is the head of operations.",
        "The current vendor contract ends in March.",
        "A pilot with five users is planned for February.",
    ]) + "\n"


def build_key(account_id: str, unique: str) -> str:
    return f"{account_id}/probe-{unique}.txt"


def build_s3_uri(key: str, version_id: str) -> str:
    return f"s3://{BUCKET}/{key}?versionId={version_id}"


def build_put_params(key: str, body: bytes) -> dict:
    return {"Bucket": BUCKET, "Key": key, "Body": body}


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P06", "document")
    sts, s3 = make_client(session, "sts"), make_client(session, "s3")
    who = call(sts.get_caller_identity)
    if not who["ok"]:
        probe.step("sts", {}, who)
        probe.finish("FAIL", key_lines=["Identity call failed."])
        return exit_code("FAIL")
    key = build_key(who["response"]["Account"], uuid.uuid4().hex)
    params = build_put_params(key, build_probe_note().encode("utf-8"))
    put = call(s3.put_object, **params)
    probe.step("s3 put_object", {"Bucket": BUCKET, "Key": key}, put)
    version = (put.get("response") or {}).get("VersionId")
    lines = [f"upload: {'ok' if put['ok'] else put['error']['code'] + ': ' + str(put['error']['message'])}",
             f"version id returned: {bool(version)}"]
    if not (put["ok"] and version):
        lines.append("Fallback for all entries: send the document's content as a text block.")
        probe.finish("FAIL", key_lines=lines)
        return exit_code("FAIL")
    content = [_mcp.text_block("Please give me a one line summary of the attached note."),
               _mcp.document_block(FILENAME, build_s3_uri(key, version))]
    payload = _mcp.send_message_payload(content, SANDBOX, 21, SOURCE_PRODUCT)
    reply = _mcp.call_tool(session, payload)
    probe.step("sendMessage with document", payload, reply)
    text = _mcp.reply_text(reply.get("body"))
    fields = _mcp.reply_fields(reply.get("body"))
    read_it = any(word in text.lower() for word in ("order desk", "harbour", "vendor", "pilot", "budget"))
    lines += [f"agent status: {fields['status']}", f"answer mentions the note: {read_it}"]
    probe.finish("PASS" if read_it else "FAIL", key_lines=lines,
                 decision="" if read_it else "If the bucket refuses the Sandbox, send the content as a text block.")
    return exit_code("PASS" if read_it else "FAIL")


if __name__ == "__main__":
    sys.exit(main())
