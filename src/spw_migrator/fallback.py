from __future__ import annotations

from .java_analyzer import JavaSummary
from .ts_translator import build_main_ts, build_test_ts


def fallback_page_or_helper(
    summary: JavaSummary,
    source_path: str,
    source_code: str | None = None,
    reason: str | None = None,
    target_path: str | None = None,
) -> str:
    """Deterministic, compilable Selenium Java -> Playwright TS migration.

    This is no longer a content-migrated fallback. It performs rule-based locator, method,
    assertion, driver, and page-object call migration. Statements that cannot be
    converted safely are preserved as comments so the file stays compilable and
    Copilot/LLM repair can use the exact source context.
    """
    code, _ = build_main_ts(summary, source_path, source_code or "", target_path or source_path.replace(".java", ".ts"))
    return code


def fallback_test(
    summary: JavaSummary,
    source_path: str,
    source_code: str | None = None,
    reason: str | None = None,
    target_path: str | None = None,
) -> str:
    code, _ = build_test_ts(summary, source_path, source_code or "", target_path or source_path.replace(".java", ".spec.ts"))
    return code
