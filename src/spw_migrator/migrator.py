from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

from .config import Settings
from .fallback import fallback_page_or_helper, fallback_test
from .ts_translator import build_main_ts, build_test_ts, write_content_mapping_csv
from .java_analyzer import analyze_java
from .llm.prompts import SYSTEM_PROMPT, build_conversion_prompt
from .llm.providers import LLMClient
from .mapping import build_mapping, target_for_source, write_mapping_csv, merge_mapping_csv
from .models import MappingRow, SourceFile
from .rag.index import RagIndex
from .scanner import scan_project, test_folders, write_structure_report
from .writer import append_event, copy_resource, render_templates, write_summary, write_ts_file

log = logging.getLogger("spw.migrator")
console = Console()


class MigrationAgent:
    def __init__(self, selenium_root: Path, target_root: Path, workspace: Path, settings: Settings):
        self.selenium_root = selenium_root
        self.target_root = target_root
        self.workspace = workspace
        self.settings = settings
        self.llm = LLMClient(settings)
        self.rows: list[MappingRow] = []
        self._llm_failures = 0
        self._llm_successes = 0
        self._llm_attempted_files = 0
        self._llm_disabled_reason: str | None = None

    def analyze(self) -> list[SourceFile]:
        log.info("Scanning Selenium project: %s", self.selenium_root)
        files = scan_project(self.selenium_root)
        write_structure_report(files, self.workspace)
        self.rows = build_mapping(files)
        merge_mapping_csv(self.rows, self.workspace)
        log.info("Found %d migratable files. Reports written under %s", len(files), self.workspace / "reports")
        return files

    def build_index(self, files: list[SourceFile]) -> RagIndex:
        log.info("Building local RAG index over Java/resources/pom/test files...")
        index = RagIndex.build(files, self.settings)
        index.save(self.workspace)
        log.info("RAG index created with %d chunks", len(index.chunks))
        return index

    def create_target(self) -> None:
        log.info("Creating Playwright TypeScript target framework: %s", self.target_root)
        self.target_root.mkdir(parents=True, exist_ok=True)
        render_templates(self.target_root, project_name=self.target_root.name)
        log.info("Target Playwright framework shell created")

    def _convert_java_file(self, source: SourceFile, index: RagIndex, mode: str) -> tuple[str, bool, str, str, str | None]:
        """Convert one Java file.

        Current strategy is LLM-first. If the provider/API fails or the output is unsafe/empty,
        the deterministic translator generates a compilable TypeScript file and adds a
        MIGRATION_REVIEW header explaining that the LLM was attempted or unavailable.
        """
        summary = analyze_java(source.path)
        raw_source_code = source.path.read_text(encoding="utf-8", errors="ignore")
        mapping = target_for_source(source)

        should_use_llm, skip_reason = self._should_use_llm(source, mode, len(raw_source_code), len(summary.methods))
        fallback_code = self._fallback_for(source, summary, raw_source_code, mapping.target_path, skip_reason)

        if not should_use_llm:
            console.print(f"[yellow]LLM not used[/yellow] file={source.relative_path} reason={skip_reason}")
            # Make fallback provenance visible inside the generated file unless the user explicitly turned LLM off.
            if skip_reason and "=off" not in skip_reason:
                return self._review_header(skip_reason, source.relative_path) + fallback_code, False, self.llm.provider, self.llm.model, skip_reason
            return fallback_code, False, self.llm.provider, self.llm.model, skip_reason

        source_code, source_was_trimmed = _limit_source_for_llm(raw_source_code, self.settings.max_source_chars)
        query = f"{source.relative_path} {source.class_name or ''} {' '.join(summary.imports)} {' '.join(summary.methods)} {mode}"
        chunks = index.search(query, top_k=self.settings.max_context_chunks, max_chars=self.settings.max_context_chars)
        prompt = build_conversion_prompt(
            source_path=source.relative_path,
            target_path=mapping.target_path,
            source_code=source_code,
            java_summary=summary,
            chunks=chunks,
            mode=mode,
        )
        if source_was_trimmed:
            log.warning(
                "Source file %s was trimmed for LLM prompt: original_chars=%d max_source_chars=%d",
                source.relative_path,
                len(raw_source_code),
                self.settings.max_source_chars,
            )
            console.print(
                f"[yellow]Large source[/yellow] {source.relative_path} chars={len(raw_source_code)}; "
                f"sending bounded prompt chars={len(source_code)}. Increase MAX_SOURCE_CHARS for larger full-file prompts."
            )

        self._llm_attempted_files += 1
        console.print(f"[bold cyan]LLM full-file migration attempt[/bold cyan] {source.relative_path}")
        result = self.llm.generate(SYSTEM_PROMPT, prompt)
        if result.used_llm and result.text.strip():
            code = _normalize_llm_typescript(result.text, source.relative_path, mapping.target_path)
            validation_issue = _llm_output_issue(code)
            if validation_issue:
                self._llm_failures += 1
                reason = f"LLM output rejected: {validation_issue}"
                console.print(f"[yellow]{reason}. Using deterministic translated fallback for this file.[/yellow]")
                return self._review_header(reason, source.relative_path) + fallback_code, False, result.provider, result.model, reason
            self._llm_successes += 1
            return self._generated_header(source.relative_path, result.provider, result.model) + code, True, result.provider, result.model, None

        self._llm_failures += 1
        reason = result.error or "LLM returned empty response"
        if self._circuit_breaker_active():
            self._llm_disabled_reason = (
                f"LLM disabled for remaining files after {self._llm_failures} failed request(s). "
                f"Last error: {reason}"
            )
            console.print(f"[red]{self._llm_disabled_reason}[/red]")
        return self._review_header(reason, source.relative_path) + fallback_code, False, result.provider, result.model, reason

    def _fallback_for(self, source: SourceFile, summary, raw_source_code: str, target_path: str, reason: str | None) -> str:
        if source.kind == "test":
            return fallback_test(summary, source.relative_path, raw_source_code, reason, target_path)
        return fallback_page_or_helper(summary, source.relative_path, raw_source_code, reason, target_path)

    def _generated_header(self, source_path: str, provider: str, model: str) -> str:
        return (
            "/*\n"
            f" * Generated by SPW LLM-first migration.\n"
            f" * Source: {source_path}\n"
            f" * Provider: {provider}:{model}\n"
            " * Review any MIGRATION_REVIEW comments before production execution.\n"
            " */\n"
        )

    def _review_header(self, reason: str | None, source_path: str) -> str:
        safe_reason = (reason or "LLM unavailable").replace("*/", "* /")[:1000]
        return (
            "/*\n"
            f" * MIGRATION_REVIEW: LLM full-file conversion was attempted or requested for {source_path},\n"
            f" * but this file used deterministic translation because: {safe_reason}\n"
            " * The generated TypeScript remains compilable where possible, and doubtful Java statements\n"
            " * are preserved as MIGRATION_REVIEW comments for Copilot/LLM repair.\n"
            " */\n"
        )

    def migrate_main(self, files: list[SourceFile] | None = None, index: RagIndex | None = None) -> list[MappingRow]:
        files = files or self.analyze()
        index = index or self.build_index(files)
        main_files = [f for f in files if f.kind in {"page", "api", "ui_base", "main_resource", "pom"}]
        rows = []
        log.info("Migrating Selenium src/main first (%d files/resources)...", len(main_files))
        console.print(
            f"[bold]migrate-main mode[/bold] LLM_MODE={self.settings.llm_mode} "
            f"LLM_MAIN_MODE={self.settings.main_llm_mode} timeout={int(self.settings.llm_timeout_seconds)}s "
            f"hard_timeout={int(self.settings.llm_hard_timeout_seconds)}s retries={self.settings.llm_max_retries} "
            f"max_llm_files={self.settings.max_llm_files_per_run}"
        )
        if self.settings.main_llm_mode != "off":
            console.print(
                "[green]LLM-first main migration:[/green] every Java src/main file will get an LLM conversion attempt before deterministic fallback."
            )
        else:
            console.print(
                "[yellow]LLM disabled for src/main:[/yellow] use --llm-main-mode all or set LLM_MAIN_MODE=all for full LLM conversion."
            )
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(), TimeElapsedColumn()) as progress:
            task = progress.add_task("Migrating src/main", total=len(main_files))
            for f in main_files:
                mapping = target_for_source(f)
                try:
                    progress.update(task, description=f"Migrating {f.relative_path}")
                    console.print(f"[cyan]Processing[/cyan] {f.relative_path} -> {mapping.target_path}")
                    target = self.target_root / mapping.target_path
                    if f.kind == "main_resource":
                        copy_resource(f.path, target)
                        mapping.status = "migrated"
                        mapping.notes = "resource copied"
                    elif f.kind == "pom":
                        copy_resource(f.path, target)
                        mapping.status = "migrated"
                        mapping.notes = "original pom copied for traceability"
                    else:
                        code, used_llm, provider, model, reason = self._convert_java_file(f, index, "src-main")
                        write_ts_file(target, code)
                        self._record_content_mapping(f, mapping)
                        mapping.status = "migrated"
                        mapping.notes = f"{'LLM' if used_llm else 'fallback'} via {provider}:{model}"
                        if reason:
                            mapping.notes += f"; reason={reason[:240]}"
                    append_event(self.workspace, {"source": mapping.source_path, "target": mapping.target_path, "status": mapping.status, "notes": mapping.notes})
                except Exception as exc:
                    log.exception("Failed to migrate %s", f.relative_path)
                    mapping.status = "failed"
                    mapping.notes = str(exc)
                rows.append(mapping)
                progress.advance(task)
        merge_mapping_csv(rows, self.workspace)
        write_summary(self.workspace, rows)
        self._print_llm_stats()
        return rows

    def migrate_tests(self, folder: str, files: list[SourceFile] | None = None, index: RagIndex | None = None) -> list[MappingRow]:
        files = files or self.analyze()
        index = index or self.build_index(files)
        available = test_folders(files)
        if folder.upper() == "ALL":
            selected = [f for f in files if f.kind == "test"]
            log.info("Migrating ALL test folders: %s", ", ".join(available))
        else:
            selected = [f for f in files if f.kind == "test" and (f.folder or "").lower() == folder.lower()]
            if not selected:
                raise ValueError(f"Test folder '{folder}' not found. Available folders: {available}")
            log.info("Migrating test folder '%s' with %d Java test files", folder, len(selected))

        rows = []
        console.print(
            f"[bold]migrate-tests mode[/bold] folder={folder} LLM_MODE={self.settings.llm_mode} "
            f"LLM_TEST_MODE={self.settings.test_llm_mode} timeout={int(self.settings.llm_timeout_seconds)}s "
            f"hard_timeout={int(self.settings.llm_hard_timeout_seconds)}s retries={self.settings.llm_max_retries} "
            f"max_llm_files={self.settings.max_llm_files_per_run}"
        )
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(), TimeElapsedColumn()) as progress:
            task = progress.add_task("Migrating tests", total=len(selected))
            for f in selected:
                mapping = target_for_source(f)
                try:
                    progress.update(task, description=f"Migrating {f.relative_path}")
                    console.print(f"[cyan]Processing[/cyan] {f.relative_path} -> {mapping.target_path}")
                    code, used_llm, provider, model, reason = self._convert_java_file(f, index, "test-folder")
                    write_ts_file(self.target_root / mapping.target_path, code)
                    self._record_content_mapping(f, mapping)
                    mapping.status = "migrated"
                    mapping.notes = f"{'LLM' if used_llm else 'fallback'} via {provider}:{model}"
                    if reason:
                        mapping.notes += f"; reason={reason[:240]}"
                    append_event(self.workspace, {"source": mapping.source_path, "target": mapping.target_path, "status": mapping.status, "notes": mapping.notes})
                except Exception as exc:
                    log.exception("Failed to migrate %s", f.relative_path)
                    mapping.status = "failed"
                    mapping.notes = str(exc)
                rows.append(mapping)
                progress.advance(task)
        merge_mapping_csv(rows, self.workspace)
        write_summary(self.workspace, rows)
        self._print_llm_stats()
        return rows

    def _record_content_mapping(self, source: SourceFile, mapping: MappingRow) -> None:
        """Write method/locator/test one-to-one content mapping report."""
        if source.kind not in {"page", "api", "ui_base", "test"}:
            return
        try:
            summary = analyze_java(source.path)
            raw_source_code = source.path.read_text(encoding="utf-8", errors="ignore")
            if source.kind == "test":
                _, content_rows = build_test_ts(summary, source.relative_path, raw_source_code, mapping.target_path)
            else:
                _, content_rows = build_main_ts(summary, source.relative_path, raw_source_code, mapping.target_path)
            if content_rows:
                write_content_mapping_csv(self.workspace, content_rows)
        except Exception as exc:
            log.warning("Could not write content mapping for %s: %s", source.relative_path, exc)

    def copy_test_resources(self, files: list[SourceFile]) -> list[MappingRow]:
        selected = [f for f in files if f.kind == "test_resource"]
        rows = []
        for f in selected:
            mapping = target_for_source(f)
            try:
                copy_resource(f.path, self.target_root / mapping.target_path)
                mapping.status = "migrated"
                mapping.notes = "test resource copied"
            except Exception as exc:
                mapping.status = "failed"
                mapping.notes = str(exc)
            rows.append(mapping)
        if rows:
            merge_mapping_csv(rows, self.workspace)
        return rows

    def _should_use_llm(self, source: SourceFile, mode: str, source_chars: int, method_count: int) -> tuple[bool, str | None]:
        if self.settings.llm_mode == "off":
            return False, "LLM_MODE=off"

        effective = self.settings.llm_mode
        if mode == "src-main":
            effective = self.settings.main_llm_mode if self.settings.main_llm_mode != "auto" else self.settings.llm_mode
        elif mode == "test-folder":
            effective = self.settings.test_llm_mode if self.settings.test_llm_mode != "auto" else self.settings.llm_mode

        if effective == "off":
            return False, f"{('LLM_MAIN_MODE' if mode == 'src-main' else 'LLM_TEST_MODE')}=off"
        if self.llm.provider == "offline" or self.llm.client is None:
            return False, "LLM provider is offline, OpenAI SDK is missing, or API key is missing"
        if self._llm_disabled_reason:
            return False, self._llm_disabled_reason
        if self._circuit_breaker_active():
            return False, f"LLM circuit breaker active after {self._llm_failures} failures"
        if self.settings.max_llm_files_per_run and self._llm_attempted_files >= self.settings.max_llm_files_per_run:
            return False, f"MAX_LLM_FILES_PER_RUN reached ({self.settings.max_llm_files_per_run})"

        if effective == "all":
            return True, None

        # auto mode is still LLM-first for normal project files. It only skips files that are
        # much larger than the configured prompt budget. Use effective=all to force an attempt.
        if source_chars > self.settings.max_llm_source_chars:
            return False, f"source_chars={source_chars} exceeds MAX_LLM_SOURCE_CHARS={self.settings.max_llm_source_chars}; use --llm-main-mode all or increase MAX_LLM_SOURCE_CHARS"
        return True, None

    def _circuit_breaker_active(self) -> bool:
        return bool(self.settings.llm_failure_circuit_breaker and self._llm_failures >= self.settings.llm_failure_circuit_breaker)

    def _print_llm_stats(self) -> None:
        console.print(
            f"[bold]LLM stats[/bold] attempted={self._llm_attempted_files} success={self._llm_successes} "
            f"failed={self._llm_failures} disabled_reason={self._llm_disabled_reason or 'none'}"
        )


def _strip_markdown_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def _normalize_llm_typescript(text: str, source_path: str, target_path: str) -> str:
    code = _strip_markdown_fence(text)
    # Some models prepend explanations before the first import/comment. Keep the TypeScript-looking part.
    match = re.search(r"(?m)^(?:/\*|//|import\s|export\s|test\.)", code)
    if match and match.start() > 0:
        code = code[match.start():].strip()
    # Replace forbidden placeholder markers while preserving review semantics.
    code = re.sub(r"\bTODO\b", "MIGRATION_REVIEW", code, flags=re.IGNORECASE)
    code = re.sub(r"\bFIXME\b", "MIGRATION_REVIEW", code, flags=re.IGNORECASE)
    code = re.sub(
        r"throw\s+new\s+Error\s*\(\s*(['\"])(?:MIGRATION_REVIEW|todo|not implemented|placeholder).*?\1\s*\)\s*;?",
        "// MIGRATION_REVIEW: LLM emitted a placeholder throw here; original Java statement needs semantic review.",
        code,
        flags=re.IGNORECASE,
    )
    return code.strip() + "\n"


def _llm_output_issue(code: str) -> str | None:
    stripped = code.strip()
    if not stripped:
        return "empty output"
    if stripped.startswith("I ") or stripped.lower().startswith("here is"):
        return "output looks like explanation, not TypeScript"
    if "```" in stripped:
        return "markdown fence remained in output"
    if re.search(r"throw\s+new\s+Error\s*\(\s*['\"](?:todo|not implemented|placeholder)", stripped, re.I):
        return "placeholder throw statement"
    return None


def _limit_source_for_llm(source_code: str, max_chars: int) -> tuple[str, bool]:
    """Keep LLM prompts bounded so very large Java files do not trigger read timeouts.

    We preserve the beginning and end of the Java file because imports, class fields,
    constructors, and trailing methods are typically the most important for migration.
    The mapping report still records the exact source file, and the fallback remains safe.
    """
    if len(source_code) <= max_chars:
        return source_code, False
    head_chars = max_chars // 2
    tail_chars = max_chars - head_chars
    trimmed = (
        source_code[:head_chars]
        + "\n\n/* MIGRATION NOTE: Source was trimmed for this LLM request to avoid provider timeout. "
        + f"Original length: {len(source_code)} chars. "
        + "Re-run with higher MAX_SOURCE_CHARS/LLM_TIMEOUT_SECONDS for full-file conversion if needed. */\n\n"
        + source_code[-tail_chars:]
    )
    return trimmed, True
