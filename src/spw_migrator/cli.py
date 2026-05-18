from __future__ import annotations

import importlib
import platform
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.table import Table

from .config import load_settings
from .logging_setup import console, setup_logging
from .mapping import build_mapping, merge_mapping_csv, write_mapping_csv
from .scanner import scan_project, test_folders, write_structure_report
from .writer import write_summary

app = typer.Typer(help="Selenium Java to Playwright TypeScript RAG migrator")


def _apply_llm_overrides(settings, llm_mode: Optional[str], llm_main_mode: Optional[str], llm_test_mode: Optional[str]):
    allowed = {"auto", "all", "off"}
    for label, value in [("llm_mode", llm_mode), ("main_llm_mode", llm_main_mode), ("test_llm_mode", llm_test_mode)]:
        if value is None:
            continue
        normalized = value.lower().strip()
        if normalized not in allowed:
            raise typer.BadParameter(f"{label} must be one of auto, all, off")
        setattr(settings, label, normalized)


def _load_agent_class():
    """Lazy-load MigrationAgent so `spw analyze` can run even if migration-only deps fail."""
    try:
        from .migrator import MigrationAgent
        return MigrationAgent
    except SyntaxError as exc:
        raise typer.BadParameter(
            "Python could not import the migration engine because a syntax error was found. "
            f"Details: {exc}. Run `spw doctor --verbose` and reinstall with `pip install -e .`."
        ) from exc
    except Exception as exc:
        raise typer.BadParameter(
            "Python could not import the migration engine. "
            f"Details: {exc.__class__.__name__}: {exc}. Run `spw doctor --verbose`."
        ) from exc


def _agent(
    selenium_root: Path,
    target_root: Optional[Path],
    workspace: Path,
    env_file: Optional[Path],
    llm_mode: Optional[str] = None,
    llm_main_mode: Optional[str] = None,
    llm_test_mode: Optional[str] = None,
):
    settings = load_settings(env_file)
    _apply_llm_overrides(settings, llm_mode, llm_main_mode, llm_test_mode)
    setup_logging(workspace, settings.log_level)
    MigrationAgent = _load_agent_class()
    return MigrationAgent(
        selenium_root=selenium_root.resolve(),
        target_root=(target_root or Path("playwright-ts-output")).resolve(),
        workspace=workspace.resolve(),
        settings=settings,
    )


@app.command()
def analyze(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False, help="Root of Selenium Java project"),
    workspace: Path = typer.Option(Path("migration-workspace"), help="Migration workspace for reports/index/logs"),
    env_file: Optional[Path] = typer.Option(None, help="Optional .env path"),
):
    """Analyze Selenium structure and create reports without calling LLM or migration engine."""
    settings = load_settings(env_file)
    setup_logging(workspace, settings.log_level)
    console.print(f"[cyan]Analyzing Selenium project[/cyan] root={selenium_root.resolve()}")
    files = scan_project(selenium_root.resolve())
    write_structure_report(files, workspace.resolve())
    rows = build_mapping(files)
    merge_mapping_csv(rows, workspace.resolve())
    write_summary(workspace.resolve(), rows)
    folders = test_folders(files)
    console.print(f"[green]Analysis complete.[/green] Files: {len(files)}")
    console.print(f"Test folders: {', '.join(folders) if folders else 'none found'}")
    console.print(f"Reports: {(workspace / 'reports').resolve()}")


@app.command()
def doctor(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Print detailed import/version diagnostics."),
):
    """Validate Python version, imports, and package entrypoint health."""
    console.print("[bold]SPW migrator doctor[/bold]")
    console.print(f"Python: {sys.version.split()[0]} ({platform.python_implementation()})")
    console.print(f"Executable: {sys.executable}")
    if sys.version_info < (3, 10):
        console.print("[red]Python 3.10+ is required. Create a new venv using Python 3.10, 3.11, or 3.12.[/red]")
        raise typer.Exit(code=1)

    modules = [
        "spw_migrator.config",
        "spw_migrator.scanner",
        "spw_migrator.mapping",
        "spw_migrator.java_analyzer",
        "spw_migrator.fallback",
        "spw_migrator.llm.providers",
        "spw_migrator.rag.index",
        "spw_migrator.migrator",
    ]
    failed = []
    for name in modules:
        try:
            module = importlib.import_module(name)
            if verbose:
                console.print(f"[green]OK[/green] import {name} from {getattr(module, '__file__', 'built-in')}")
        except Exception as exc:
            failed.append((name, exc))
            console.print(f"[red]FAIL[/red] import {name}: {exc.__class__.__name__}: {exc}")

    if failed:
        console.print("[red]Doctor failed. Remove the old venv and reinstall from this fixed ZIP.[/red]")
        raise typer.Exit(code=1)
    console.print("[green]Doctor passed. CLI imports are healthy.[/green]")


@app.command("create-target")
def create_target(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False),
    target_root: Path = typer.Option(..., help="Output Playwright TypeScript project root"),
    workspace: Path = typer.Option(Path("migration-workspace")),
    env_file: Optional[Path] = typer.Option(None),
):
    """Create Playwright TypeScript framework shell."""
    agent = _agent(selenium_root, target_root, workspace, env_file)
    agent.create_target()
    console.print(f"[green]Created target framework:[/green] {target_root}")


@app.command("migrate-main")
def migrate_main(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False),
    target_root: Path = typer.Option(...),
    workspace: Path = typer.Option(Path("migration-workspace")),
    env_file: Optional[Path] = typer.Option(None),
    llm_mode: Optional[str] = typer.Option(None, help="Override LLM_MODE: auto, all, off"),
    llm_main_mode: Optional[str] = typer.Option(None, help="Override LLM_MAIN_MODE for this command: auto, all, off. Default from .env is all for LLM-first full-file migration."),
):
    """Migrate src/main/java and src/main/resources first."""
    agent = _agent(selenium_root, target_root, workspace, env_file, llm_mode=llm_mode, llm_main_mode=llm_main_mode)
    if not target_root.exists():
        agent.create_target()
    files = agent.analyze()
    index = agent.build_index(files)
    agent.migrate_main(files, index)
    agent.copy_test_resources(files)
    console.print("[green]src/main migration complete.[/green]")


@app.command("list-test-folders")
def list_test_folders(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False),
):
    """List available Selenium test domain folders."""
    files = scan_project(selenium_root)
    folders = test_folders(files)
    table = Table(title="Selenium test folders")
    table.add_column("Folder")
    table.add_column("Java files")
    for folder in folders:
        count = len([f for f in files if f.kind == "test" and f.folder == folder])
        table.add_row(folder, str(count))
    console.print(table)


@app.command("migrate-tests")
def migrate_tests(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False),
    target_root: Path = typer.Option(...),
    workspace: Path = typer.Option(Path("migration-workspace")),
    folder: str = typer.Option(..., help="Folder under src/test/java/.../tests, e.g. payment, customer, or ALL"),
    env_file: Optional[Path] = typer.Option(None),
    llm_mode: Optional[str] = typer.Option(None, help="Override LLM_MODE: auto, all, off"),
    llm_test_mode: Optional[str] = typer.Option(None, help="Override LLM_TEST_MODE for this command: auto, all, off"),
):
    """Migrate all Java tests inside a selected Selenium test folder."""
    agent = _agent(selenium_root, target_root, workspace, env_file, llm_mode=llm_mode, llm_test_mode=llm_test_mode)
    if not target_root.exists():
        agent.create_target()
    files = agent.analyze()
    index = agent.build_index(files)
    agent.migrate_tests(folder, files, index)
    console.print(f"[green]Test migration complete for folder:[/green] {folder}")


@app.command()
def migrate(
    selenium_root: Path = typer.Option(..., exists=True, file_okay=False),
    target_root: Path = typer.Option(...),
    workspace: Path = typer.Option(Path("migration-workspace")),
    folder: str = typer.Option(..., help="Test folder to migrate after src/main, e.g. payment or ALL"),
    env_file: Optional[Path] = typer.Option(None),
    llm_mode: Optional[str] = typer.Option(None, help="Override LLM_MODE: auto, all, off"),
    llm_main_mode: Optional[str] = typer.Option(None, help="Override LLM_MAIN_MODE for this command: auto, all, off. Default from .env is all for LLM-first full-file migration."),
    llm_test_mode: Optional[str] = typer.Option(None, help="Override LLM_TEST_MODE for this command: auto, all, off"),
):
    """Create target, analyze, index, migrate src/main, copy resources, then migrate a selected test folder."""
    agent = _agent(
        selenium_root,
        target_root,
        workspace,
        env_file,
        llm_mode=llm_mode,
        llm_main_mode=llm_main_mode,
        llm_test_mode=llm_test_mode,
    )
    agent.create_target()
    files = agent.analyze()
    index = agent.build_index(files)
    main_rows = agent.migrate_main(files, index)
    resource_rows = agent.copy_test_resources(files)
    test_rows = agent.migrate_tests(folder, files, index)
    all_rows = main_rows + resource_rows + test_rows
    write_mapping_csv(all_rows, workspace)
    write_summary(workspace, all_rows)
    console.print("[bold green]End-to-end migration complete.[/bold green]")


@app.command()
def verify(
    target_root: Path = typer.Option(..., exists=True, file_okay=False),
    workspace: Path = typer.Option(Path("migration-workspace")),
):
    """Verify mapped target files exist after migration."""
    import csv

    mapping = workspace / "reports" / "file_mapping.csv"
    if not mapping.exists():
        raise typer.BadParameter(f"Mapping file not found: {mapping}")
    missing = []
    total = 0
    with mapping.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            total += 1
            target = target_root / row["target_path"]
            if row.get("status") == "migrated" and not target.exists():
                missing.append(row["target_path"])
    if missing:
        console.print("[red]Missing mapped target files:[/red]")
        for item in missing:
            console.print(f" - {item}")
        raise typer.Exit(code=1)
    console.print(f"[green]Verification passed.[/green] {total} mapped files checked.")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
