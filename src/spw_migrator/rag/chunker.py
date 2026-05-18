from __future__ import annotations

import hashlib
import re
from pathlib import Path

from ..models import Chunk, SourceFile


def _symbols(text: str) -> list[str]:
    class_names = re.findall(r"\bclass\s+(\w+)", text)
    methods = re.findall(r"(?:public|private|protected)\s+(?:static\s+)?[\w<>\[\], ?]+\s+(\w+)\s*\(", text)
    fields = re.findall(r"@FindBy|By\.|WebElement|WebDriver|TestNG|JUnit|Allure|Extent", text)
    return sorted(set(class_names + methods + fields))


def chunk_text(text: str, max_chars: int = 4500, overlap: int = 600) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def chunks_for_files(files: list[SourceFile]) -> list[Chunk]:
    out: list[Chunk] = []
    for f in files:
        text = f.path.read_text(encoding="utf-8", errors="ignore")
        for i, part in enumerate(chunk_text(text)):
            digest = hashlib.sha1(f"{f.relative_path}:{i}".encode()).hexdigest()[:16]
            out.append(Chunk(id=digest, path=f.relative_path, kind=f.kind, text=part, symbols=_symbols(part)))
    return out
