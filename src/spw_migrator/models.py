from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Literal

SourceKind = Literal["page", "api", "ui_base", "main_resource", "test", "test_resource", "pom", "other"]
TargetKind = Literal["page", "api", "ui_base", "resource", "test", "config", "other"]


@dataclass
class SourceFile:
    path: Path
    relative_path: str
    kind: SourceKind
    package: str | None = None
    class_name: str | None = None
    folder: str | None = None


@dataclass
class MappingRow:
    source_path: str
    target_path: str
    source_kind: str
    target_kind: str
    status: str = "planned"
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Chunk:
    id: str
    path: str
    kind: str
    text: str
    symbols: list[str]
