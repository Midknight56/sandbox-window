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
.answer .line { min-height:1.2em; }
.answer ul { margin:4px 0; padding-left:1.3em; }
.answer strong { font-weight:800; }
.answer code { font-family:ui-monospace,Consolas,monospace; font-size:.92em; }
.answer-table { border-collapse:collapse; width:100%; margin:6px 0; font-size:13px; white-space:normal; }
.answer-table th, .answer-table td { text-align:left; vertical-align:top; padding:4px 6px; border-bottom:1px solid var(--edge); overflow-wrap:break-word; }
.answer-table th { font-weight:800; }
.nobreak { white-space:nowrap; }
@media (max-width:640px) { .split { grid-template-columns:1fr; } .glass { display:none; } }
"""

JS = r"""
(function () {
  var data = JSON.parse(document.getElementById("cassette-data").textContent);
  var left = document.getElementById("you"), right = document.getElementById("aws");
  var next = document.querySelector('[data-testid="next"]'), all = document.querySelector('[data-testid="all"]');
  var shown = 0;
  // the agent's answer, formatted: the same steps as richtext.py (a table, a list, **bold**, `code`); every text goes in as text, never as HTML
  function pieces(text, parent) {
    text.split(/(\s+)/).forEach(function (part) {
      if (part.trim() && part.length > 5 && /[-\/:]/.test(part)) {
        var s = document.createElement("span");
        s.className = "nobreak";
        s.textContent = part;
        parent.appendChild(s);
      } else if (part) {
        parent.appendChild(document.createTextNode(part));
      }
    });
  }
  function inline(text, parent) {
    text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).forEach(function (chunk) {
      if (chunk.length > 2 && chunk.charAt(0) === "`" && chunk.charAt(chunk.length - 1) === "`") {
        var c = document.createElement("code");
        c.textContent = chunk.slice(1, -1);
        parent.appendChild(c);
      } else if (chunk.length > 4 && chunk.slice(0, 2) === "**" && chunk.slice(-2) === "**") {
        var b = document.createElement("strong");
        pieces(chunk.slice(2, -2), b);
        parent.appendChild(b);
      } else if (chunk) {
        pieces(chunk, parent);
      }
    });
  }
  function cells(line) {
    line = line.trim();
    if (line.length < 3 || line.charAt(0) !== "|" || line.charAt(line.length - 1) !== "|") { return null; }
    return line.slice(1, -1).split("|").map(function (c) { return c.trim(); });
  }
  function table(lines) {
    var head = cells(lines[0]);
    if (!head || lines.length < 2) { return null; }
    var rule = cells(lines[1]);
    if (!rule || rule.length !== head.length || !rule.every(function (c) { return /^:?-{3,}:?$/.test(c); })) { return null; }
    var rows = [], used = 2;
    while (used < lines.length && lines[used].trim().charAt(0) === "|") {
      var row = cells(lines[used]);
      if (!row || row.length !== head.length) { return null; }
      rows.push(row);
      used++;
    }
    var t = document.createElement("table");
    t.className = "answer-table";
    var hr = document.createElement("tr");
    head.forEach(function (c) { var th = document.createElement("th"); inline(c, th); hr.appendChild(th); });
    var thead = document.createElement("thead"); thead.appendChild(hr); t.appendChild(thead);
    var tbody = document.createElement("tbody");
    rows.forEach(function (r) {
      var tr = document.createElement("tr");
      r.forEach(function (c) { var td = document.createElement("td"); inline(c, td); tr.appendChild(td); });
      tbody.appendChild(tr);
    });
    t.appendChild(tbody);
    return { node: t, used: used };
  }
  function formatAnswer(text) {
    var lines = String(text).replace(/\r\n/g, "\n").split("\n"), root = document.createElement("div"), i = 0;
    root.className = "answer";
    while (i < lines.length) {
      var line = lines[i];
      if (line.trim().charAt(0) === "|") {
        var made = table(lines.slice(i));
        if (made) { root.appendChild(made.node); i += made.used; continue; }
      }
      if (line.indexOf("- ") === 0 && line.length > 2) {
        var ul = document.createElement("ul");
        while (i < lines.length && lines[i].indexOf("- ") === 0 && lines[i].length > 2) {
          var li = document.createElement("li");
          inline(lines[i].slice(2), li);
          ul.appendChild(li);
          i++;
        }
        root.appendChild(ul);
        continue;
      }
      var div = document.createElement("div");
      div.className = "line";
      if (line) { inline(line, div); } else { div.textContent = "\u00a0"; }
      root.appendChild(div);
      i++;
    }
    return root;
  }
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
    } else if (item.side === "aws") {
      el.appendChild(formatAnswer(item.text));
    } else {
      el.textContent = String(item.text).trim();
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
