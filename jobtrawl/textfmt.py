"""Turn board descriptions (HTML, escaped HTML or plain text) into light Markdown.

The output uses only what a small renderer handles: `## ` headings, `- ` bullets,
`**bold**` and blank lines between paragraphs. It is idempotent, so stored rows
can be re-run through it safely.
"""

import html
import re

from bs4 import BeautifulSoup, NavigableString, Tag

_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?/?>")
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCKS = {"p", "div", "section", "article", "header", "footer", "table", "tr", "blockquote", "ul", "ol"}
_BULLET_RE = re.compile(r"^\s*[•●▪◦·∙‣⁃–—*]\s+")
_SPACE_RE = re.compile(r"[ \t\xa0  ]+")


def format_description(raw: str | None) -> str:
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Some boards double-escape: `&lt;p&gt;` decodes to real tags.
    if "&lt;" in text and _TAG_RE.search(html.unescape(text)):
        text = html.unescape(text)
    if _TAG_RE.search(text):
        text = _html_to_markdown(text)
    else:
        text = html.unescape(text)
    return _tidy(text)


def _html_to_markdown(raw: str) -> str:
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    out: list[str] = []
    _walk(soup, out)
    return "".join(out)


def _walk(node: Tag, out: list[str]) -> None:
    for child in node.children:
        if isinstance(child, NavigableString):
            out.append(_SPACE_RE.sub(" ", str(child).replace("\n", " ")))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name == "br":
            out.append("\n")
        elif name in _HEADINGS:
            text = _inline(child)
            if text:
                out.append(f"\n\n## {text}\n\n")
        elif name == "li":
            text = _inline(child)
            if text:
                out.append(f"\n- {text}\n")
        elif name in ("strong", "b"):
            text = _inline(child)
            out.append(f"**{text}**" if text else "")
        elif name in _BLOCKS:
            out.append("\n\n")
            _walk(child, out)
            out.append("\n\n")
        else:
            _walk(child, out)


def _inline(tag: Tag) -> str:
    parts: list[str] = []
    _walk(tag, parts)
    text = " ".join("".join(parts).split())
    return text.replace("****", "")


def _tidy(text: str) -> str:
    """One blank line between blocks; consecutive bullets stay a tight list."""
    out: list[str] = []
    for line in text.split("\n"):
        line = _SPACE_RE.sub(" ", line).strip()
        if not line:
            continue
        line = _BULLET_RE.sub("- ", line)
        # A whole line in bold is a heading in board HTML (`<p><strong>About</strong></p>`).
        bold = re.fullmatch(r"\*\*([^*]{2,80}?):?\*\*:?", line)
        if bold:
            line = f"## {bold.group(1).strip()}"
        # Boards use a single newline (or <br>) between paragraphs, so every
        # line is its own block, except inside a list.
        if out and not (line.startswith("- ") and out[-1].startswith("- ")):
            out.append("")
        out.append(line)
    return "\n".join(out)
