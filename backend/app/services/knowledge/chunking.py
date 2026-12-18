"""Topic-aware chunking: split on headings and paragraphs, never mid-paragraph unless one is oversized."""
import re
from dataclasses import dataclass

_HEADING = re.compile(
    r"^(#{1,6}\s+.+|(chapter|adhyaya|adhyay|section)\b.{0,70}|\d{1,3}[.)]\s+\S.{0,70}|[A-Z][A-Z0-9 ,'\-:]{3,78})$",
    re.I | re.M)
_SENT = re.compile(r"(?<=[.!?।])\s+")


@dataclass
class Chunk:
    text: str
    heading: str | None


def _is_heading(block: str) -> bool:
    b = block.strip()
    if "\n" in b or len(b) > 80 or b.endswith((".", ",", ";")):
        return False
    return bool(_HEADING.match(b))


def _split_long(par: str, max_chars: int) -> list[str]:
    parts, cur = [], ""
    for s in _SENT.split(par):
        while len(s) > max_chars:  # no sentence boundaries at all: hard split on whitespace
            cut = s.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            parts.append(s[:cut].strip())
            s = s[cut:].strip()
        if cur and len(cur) + 1 + len(s) > max_chars:
            parts.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    return parts


def chunk_text(text: str, max_chars: int = 1200) -> list[Chunk]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    chunks: list[Chunk] = []
    heading: str | None = None
    buf: list[str] = []

    def flush():
        if buf:
            chunks.append(Chunk("\n\n".join(buf), heading))
            buf.clear()

    for block in blocks:
        if _is_heading(block):
            flush()
            heading = block.lstrip("# ").strip()
            continue
        for piece in (_split_long(block, max_chars) if len(block) > max_chars else [block]):
            if buf and sum(len(x) for x in buf) + 2 * len(buf) + len(piece) > max_chars:
                flush()
            buf.append(piece)
    flush()
    return chunks
