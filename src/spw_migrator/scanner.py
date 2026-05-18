from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .java_analyzer import analyze_java
from .models import SourceFile

MAIN_PACKAGE_PART = Path("src/main/java")
TEST_PACKAGE_PART = Path("src/test/java")
MAIN_RESOURCES_PART = Path("src/main/resources")
TEST_RESOURCES_PART = Path("src/test/resources")


def _is_ignored(path: Path) -> bool:
    ignored = {"target", "build", ".git", ".idea", ".gradle", "node_modules", "dist", "out"}
    return any(part in ignored for part in path.parts)


def classify_file(root: Path, path: Path) -> SourceFile:
    rel = path.relative_to(root).as_posix()
    kind = "other"
    folder = None
    summary = None
    if path.suffix == ".java":
        summary = analyze_java(path)
        normalized = rel.replace("\\", "/")
        if normalized.startswith("src/main/java/"):
            if "/apis/" in f"/{normalized}":
                kind = "api"
            elif "/pages/" in f"/{normalized}":
                kind = "page"
            elif "/ui_base/" in f"/{normalized}":
                kind = "ui_base"
            else:
                kind = "other"
        elif normalized.startswith("src/test/java/"):
            kind = "test"
            markers = ["com/rentacenter/racpad/tests/", "com.rentacenter.racpad.tests/"]
            matched = None
            for marker in markers:
                if marker in normalized:
                    matched = normalized.split(marker, 1)[1]
                    break
            after = matched if matched is not None else normalized.split("src/test/java/", 1)[1]
            folder = after.split("/", 1)[0]
    elif rel == "pom.xml":
        kind = "pom"
    elif rel.startswith("src/main/resources/"):
        kind = "main_resource"
    elif rel.startswith("src/test/resources/"):
        kind = "test_resource"

    return SourceFile(
        path=path,
        relative_path=rel,
        kind=kind,  # type: ignore[arg-type]
        package=summary.package if summary else None,
        class_name=summary.class_name if summary else None,
        folder=folder,
    )


def scan_project(root: Path) -> list[SourceFile]:
    files: list[SourceFile] = []
    for path in root.rglob("*"):
        if not path.is_file() or _is_ignored(path):
            continue
        if path.suffix.lower() not in {".java", ".xml", ".yaml", ".yml", ".properties", ".json", ".csv", ".txt"}:
            continue
        files.append(classify_file(root, path))
    return sorted(files, key=lambda f: f.relative_path.lower())


def test_folders(files: Iterable[SourceFile]) -> list[str]:
    return sorted({f.folder for f in files if f.kind == "test" and f.folder})


def write_structure_report(files: list[SourceFile], workspace: Path) -> Path:
    reports = workspace / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            "path": f.relative_path,
            "kind": f.kind,
            "package": f.package,
            "className": f.class_name,
            "folder": f.folder,
        }
        for f in files
    ]
    out = reports / "structure_report.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out
