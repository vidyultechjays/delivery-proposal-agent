"""Document bundles: one engagement's supporting documents, addressable by (doc_id, line)."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

DocType = Literal["meeting_notes", "transcript", "email", "deck", "requirements", "internal_notes", "other"]
SUPPORTED = {".md", ".txt"}


class BundleError(Exception):
    pass


class Document(BaseModel):
    doc_id: str
    path: Path
    doc_type: DocType = "other"
    date: str | None = None
    author: str | None = None
    lines: list[str]

    def line(self, n: int) -> str:
        """1-indexed line."""
        return self.lines[n - 1]


class Bundle(BaseModel):
    name: str
    docs: dict[str, Document]
    warnings: list[str] = []

    def read_lines(self, doc_id: str, start: int, end: int) -> str:
        doc = self.docs[doc_id]  # KeyError for unknown doc
        lo, hi = max(start, 1), min(end, len(doc.lines))
        return "\n".join(f"{n}: {doc.line(n)}" for n in range(lo, hi + 1))


def load_bundle(path: Path) -> Bundle:
    path = Path(path)
    docs_dir = path / "docs"
    manifest_path = path / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {} if manifest_path.exists() else {}
    docs: dict[str, Document] = {}
    warnings: list[str] = []
    for f in sorted(docs_dir.iterdir()) if docs_dir.is_dir() else []:
        if not f.is_file():
            continue
        if f.suffix.lower() not in SUPPORTED:
            warnings.append(f"{f.name}: unsupported format, skipped")
            continue
        raw = f.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
            warnings.append(f"{f.name}: not valid UTF-8, undecodable bytes replaced")
        if not text.strip():
            warnings.append(f"{f.name}: empty, skipped")
            continue
        meta = manifest.get(f.name) or {}
        docs[f.stem] = Document(
            doc_id=f.stem,
            path=f,
            doc_type=meta.get("type", "other"),
            date=str(meta["date"]) if meta.get("date") else None,
            author=meta.get("author"),
            lines=text.splitlines(),
        )
    if not docs:
        raise BundleError(f"no supported documents in {docs_dir}")
    return Bundle(name=path.name, docs=docs, warnings=warnings)
