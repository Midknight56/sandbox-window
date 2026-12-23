"""Turn a recorded agent session into a page anyone can open. No network, no signatures, no account numbers."""
from __future__ import annotations

import json
from pathlib import Path

from pckit import redact
from pckit.agent_reply import parse_turn

CSS = """\
:root { --bg:#F3F7F9; --panel:#FFFFFF; --edge:#C9D6DD; --ink:#1C2A33; --accent:#0E8F8A; --warn:#C2571A; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font-family:system-ui,-apple-system,"Segoe UI",sans-serif; }
header { padding:16px; border-bottom:1px solid var(--edge); background:var(--panel); display:flex; gap:12px; align-items:center; justify-content:space-between; }
h1 { font-size:18px; margin:0; }
.split { display:grid; grid-template-columns:1fr 1px 1fr; gap:16px; padding:16px; }
.glass { background:var(--edge); }
.col h2 { font-size:14px; margin:0 0 12px; color:var(--accent); }
.msg { background:var(--panel); border:1px solid var(--edge); border-radius:6px; padding:12px; margin-bottom:12px; white-space:pre-wrap; }
.card { border-left:4px solid var(--warn); }
.card code { display:block; font-family:ui-monospace,Consolas,monospace; font-size:12px; margin-top:8px; white-space:pre-wrap; }
.decision { border-left:4px solid var(--accent); }
.bar { display:flex; gap:12px; }
button { padding:8px 16px; border:1px solid var(--accent); background:var(--panel); color:var(--ink); border-radius:6px; font:inherit; cursor:pointer; }
button:hover { background:var(--accent); color:#fff; }
.empty { color:#5b6b75; }
@media (max-width:640px) { .split { grid-template-columns:1fr; } .glass { display:none; } }
"""

JS = """\
(function () {
  var data = JSON.parse(document.getElementById("cassette-data").textContent);
  var left = document.getElementById("you"), right = document.getElementById("aws");
  var next = document.querySelector('[data-testid="next"]'), all = document.querySelector('[data-testid="all"]');
  var shown = 0;
  function card(item) {
    var el = document.createElement("div");
    el.className = "msg";
    if (item.kind === "approval") {
      el.className += " card";
      el.textContent = "Asks for approval: " + (item.tool_name || "a change");
      var code = document.createElement("code");
      code.textContent = JSON.stringify(item.parameters, null, 2);
      el.appendChild(code);
    } else if (item.kind === "decision") {
      el.className += " decision";
      el.textContent = "Decision: " + item.decision + (item.message ? " (" + item.message + ")" : "");
    } else if (item.kind === "document") {
      el.textContent = "File: " + item.filename;
    } else {
      el.textContent = item.text;
    }
    return el;
  }
  function step() {
    if (shown >= data.items.length) { return; }
    var item = data.items[shown++];
    (item.side === "you" ? left : right).appendChild(card(item));
    if (shown >= data.items.length) { next.disabled = true; }
  }
  if (!data.items.length) {
    document.getElementById("empty").hidden = false;
    next.disabled = true;
  }
  next.addEventListener("click", step);
  all.addEventListener("click", function () { while (shown < data.items.length) { step(); } });
})();
"""

HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sandbox Window replay</title>
<link rel="stylesheet" href="replay.css">
</head>
<body>
<header>
  <h1>Sandbox Window replay</h1>
  <div class="bar">
    <button type="button" data-testid="next">Next</button>
    <button type="button" data-testid="all">Show all</button>
  </div>
</header>
<p id="empty" class="empty" hidden>This recording has no messages.</p>
<main class="split">
  <section class="col"><h2>You</h2><div id="you" data-testid="you"></div></section>
  <div class="glass"></div>
  <section class="col"><h2>AWS</h2><div id="aws" data-testid="aws"></div></section>
</main>
<script id="cassette-data" type="application/json">__DATA__</script>
<script src="replay.js"></script>
</body>
</html>
"""


def _timeline(cassette_path: Path) -> list[dict]:
    items: list[dict] = []
    lines = [json.loads(l) for l in Path(cassette_path).read_text(encoding="utf-8").splitlines() if l.strip()]
    for line in lines:
        if line.get("kind") != "mcp" or line.get("operation") != "tools/call:sendMessage":
            continue
        for block in line["request"]["params"]["arguments"].get("content", []):
            kind = block.get("type")
            if kind == "text":
                items.append({"side": "you", "kind": "text", "text": block.get("text", "")})
            elif kind == "tool_approval_response":
                items.append({"side": "you", "kind": "decision", "decision": block.get("decision"),
                              "message": block.get("message")})
            elif kind == "document":
                items.append({"side": "you", "kind": "document", "filename": block.get("filename")})
        try:
            turn = parse_turn(line["response"])
        except Exception:
            items.append({"side": "aws", "kind": "text", "text": "(an answer this page cannot read)"})
            continue
        if turn.text:
            items.append({"side": "aws", "kind": "text", "text": turn.text})
        for request in turn.approvals:
            items.append({"side": "aws", "kind": "approval", "tool_name": request.tool_name, "parameters": request.parameters})
    # An approval card is shown before the text of the same turn would read oddly, so keep the recorded order.
    return items


def export(cassette_path: Path | str, out_dir: Path | str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    payload = redact.scrub({"items": _timeline(Path(cassette_path))}, redact.IdMap())
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    (out / "cassette.json").write_text(text, encoding="utf-8")
    embedded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    (out / "index.html").write_text(HTML.replace("__DATA__", embedded), encoding="utf-8")
    (out / "replay.js").write_text(JS, encoding="utf-8")
    (out / "replay.css").write_text(CSS, encoding="utf-8")
    return out
