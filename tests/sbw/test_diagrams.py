"""The two drawings in the repo: one SVG source each (font inside, no address outside), a picture and a one page PDF made from it."""
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("architecture", "flow")


def png_size(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


@pytest.mark.parametrize("name", NAMES)
def test_the_source_is_an_svg_with_its_font_inside_and_no_outside_address(name):
    svg = (ROOT / "docs" / "diagrams" / f"{name}.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and 'viewBox="0 0 1500 1000"' in svg
    assert "@font-face" in svg and "data:font/" in svg, "the font is inside the file"
    addresses = set(re.findall(r"https?://[^\"')\s<>]+", svg)) - {"http://www.w3.org/2000/svg"}
    assert not addresses, addresses


@pytest.mark.parametrize("name", NAMES)
def test_the_picture_and_the_pdf_come_with_the_source(name):
    assert png_size(ROOT / "docs" / "pictures" / f"{name}.png") == (3000, 2000)
    pdf = (ROOT / "docs" / "pictures" / f"{name}.pdf").read_bytes()
    assert pdf[:4] == b"%PDF" and len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 1


def test_the_mermaid_sources_are_gone_and_nothing_names_them():
    assert not list((ROOT / "docs" / "diagrams").glob("*.mmd"))
    for path in (ROOT / "README.md", *(ROOT / "tools").glob("*.py"), *(ROOT / "tests").rglob("*.py")):
        if path.name == "test_diagrams.py":
            continue
        text = path.read_text(encoding="utf-8")
        assert ".mmd" not in text and "mermaid" not in text.lower(), path


def test_the_architecture_names_the_mcp_server_and_the_queue_apart():
    svg = (ROOT / "docs" / "diagrams" / "architecture.svg").read_text(encoding="utf-8")
    assert "through the MCP server" in svg and "Your AWS account" in svg and "agent door" not in svg
