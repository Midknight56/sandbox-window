"""An agent's answer is shown as a table, a list, bold and code: the same words, nothing that can run, a broken table stays plain."""
import re
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest

from sandbox_window import replay_export, richtext

ROOT = Path(__file__).resolve().parents[2]
MORNING = ("Opportunities are owned by another agent, so I'll route there.\nYou have 1 Qualified opportunity from the last 6 months "
           "(I can widen that window if you'd like):\n\n| Opp ID | Customer | Target Close Date | Expected Spend |\n|---|---|---|---|\n"
           "| O16579758 | Brightwater Cooperative (fictional) | 2027-02-15 | $3,200 |")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.text = [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)


def parsed(html):
    p = Tags()
    p.feed(str(html))
    return p


def words(text):
    return [w for w in re.split(r"[\s\u00a0]+", text) if w]


def plain(html):
    """The words of a piece of HTML, with a space where a block ends."""
    html = re.sub(r"</(div|th|td|li|tr|ul|table)>", " ", str(html))
    return unescape(re.sub(r"<[^>]+>", "", html))


def test_the_recorded_answer_becomes_a_table_with_the_same_words_in_the_same_order():
    out = richtext.render(MORNING)
    p = parsed(out)
    names = [t for t, _ in p.tags]
    assert names.count("table") == 1 and names.count("th") == 4 and names.count("tr") == 2 and names.count("td") == 4
    raw = [w for w in re.findall(r"[^\s|]+", MORNING) if not set(w) <= {"-"}]
    assert words(plain(out)) == raw


def test_the_recorded_session_file_gives_that_answer():
    items = replay_export._timeline(ROOT / "docs" / "try-it" / "sessions" / "morning-run.jsonl")
    text = next(i["text"] for i in items if i["side"] == "aws")
    assert "| Opp ID | Customer | Target Close Date | Expected Spend |" in text and "|---|---|---|---|" in text
    assert [t for t, _ in parsed(richtext.render(text)).tags].count("th") == 4


@pytest.mark.parametrize("hostile", [
    "<script>alert(1)</script>",
    '<img src=x onerror="alert(1)">',
    'say "hi" and \'bye\' <b onmouseover=x>',
    "javascript:alert(1) and [click](javascript:alert(1))",
    "| <script>x</script> | b |\n|---|---|\n| <img src=x> | javascript:y |",
])
def test_hostile_text_stays_plain_text(hostile):
    p = parsed(richtext.render(hostile))
    tags = {t for t, _ in p.tags}
    assert tags <= {"div", "span", "table", "thead", "tbody", "tr", "th", "td", "strong", "code", "ul", "li"}
    assert not any(k.startswith("on") or k in ("href", "src") for _, a in p.tags for k in a)
    assert "<script" not in str(richtext.render(hostile)) and "<img" not in str(richtext.render(hostile))


@pytest.mark.parametrize("broken", [
    "| a | b |\n| 1 | 2 |",                       # no header line
    "| a | b |\n|---|---|\n| 1 | 2 | 3 |",        # an uneven row
    "| a | b | c |\n|---|---|\n| 1 | 2 | 3 |",    # the header line has other cells
    "| a | b |\n|--|--|\n| 1 | 2 |",              # a rule that is too short
])
def test_a_broken_table_stays_plain_text(broken):
    out = str(richtext.render(broken))
    assert "<table" not in out and "|" in unescape(out)
    assert words(plain(out)) == words(broken)


def test_bold_code_and_a_list():
    out = str(richtext.render("It is **done** for `O1`.\n- one\n- two **x**\nlast"))
    assert "<strong>done</strong>" in out and "<code>O1</code>" in out
    assert out.count("<li>") == 2 and "<ul>" in out
    assert words(plain(out)) == ["It", "is", "done", "for", "O1.", "one", "two", "x", "last"]


def test_line_breaks_stay():
    out = str(richtext.render("one\n\ntwo"))
    assert out.count('class="line"') == 3 and "&nbsp;" in out


def test_the_session_page_shows_the_table(ctx):
    from fastapi.testclient import TestClient
    from sandbox_window.web.app import create_app
    client = TestClient(create_app(ctx, port=8765), base_url="http://127.0.0.1:8765")
    (ctx.sessions_dir).mkdir(parents=True, exist_ok=True)
    (ctx.sessions_dir / "morning-run.jsonl").write_text((ROOT / "docs" / "try-it" / "sessions" / "morning-run.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    html = client.get("/sessions/morning-run").text
    assert html.count("<th>") == 4 and 'class="answer-table"' in html and "|---|" not in html
    assert 'data-testid="you-item">Which opportunities' in html and 'data-testid="aws-item"><div class="answer">' in html     # no empty line or spaces at the edge of a bubble
