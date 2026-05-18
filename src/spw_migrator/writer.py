from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from .models import MappingRow


def package_template_dir() -> Path:
    return Path(__file__).parent / "templates" / "playwright"


def render_templates(target_root: Path, project_name: str) -> None:
    template_root = package_template_dir()
    env = Environment(loader=FileSystemLoader(str(template_root)), keep_trailing_newline=True)
    for src in template_root.rglob("*"):
        if src.is_dir():
            continue
        rel = src.relative_to(template_root)
        rel_str = rel.as_posix()
        if rel_str.endswith(".j2"):
            out_rel = rel_str[:-3]
            rendered = env.get_template(rel_str).render(project_name=project_name)
            out = target_root / out_rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(rendered, encoding="utf-8")
        else:
            out = target_root / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)


def copy_resource(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def write_ts_file(target: Path, code: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code.strip() + "\n", encoding="utf-8")


def append_event(workspace: Path, event: dict[str, Any]) -> None:
    reports = workspace / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    with (reports / "migration_events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def write_summary(workspace: Path, rows: list[MappingRow]) -> Path:
    reports = workspace / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    migrated = [r for r in rows if r.status == "migrated"]
    planned = [r for r in rows if r.status == "planned"]
    failed = [r for r in rows if r.status == "failed"]
    out = reports / "migration_summary.md"
    out.write_text(
        "# Migration Summary\n\n"
        f"- Migrated: {len(migrated)}\n"
        f"- Planned: {len(planned)}\n"
        f"- Failed: {len(failed)}\n\n"
        "## Files\n\n"
        + "\n".join(f"- `{r.source_path}` → `{r.target_path}`: **{r.status}** {r.notes}" for r in rows),
        encoding="utf-8",
    )
    return out
