from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from .java_analyzer import JavaSummary, sanitize_ts_identifier
from .java_extractors import extract_all_locators, playwright_locator_expr

JAVA_TO_TS_TYPES = {
    "String": "string",
    "CharSequence": "string",
    "Integer": "number",
    "int": "number",
    "Long": "number",
    "long": "number",
    "Double": "number",
    "double": "number",
    "Float": "number",
    "float": "number",
    "BigDecimal": "number",
    "Boolean": "boolean",
    "boolean": "boolean",
    "Object": "unknown",
    "WebElement": "Locator",
    "List<WebElement>": "Locator[]",
}

@dataclass
class JavaParam:
    java_type: str
    name: str
    ts_type: str

@dataclass
class JavaMethod:
    name: str
    return_type: str
    params: list[JavaParam]
    body: str
    annotations: list[str] = field(default_factory=list)
    visibility: str = "public"
    is_static: bool = False

@dataclass
class ContentMapping:
    source_path: str
    target_path: str
    java_symbol: str
    ts_symbol: str
    symbol_type: str
    status: str
    notes: str = ""


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*", "", text)
    return text


def _brace_span(text: str, brace_start: int) -> tuple[int, int] | None:
    depth = 0
    in_string: str | None = None
    escaped = False
    for i in range(brace_start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue
        if ch in {'"', "'"}:
            in_string = ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return brace_start, i + 1
    return None


def extract_java_methods(source_code: str, class_name: str | None = None) -> list[JavaMethod]:
    methods: list[JavaMethod] = []
    pattern = re.compile(
        r"(?P<ann>(?:\s*@\w+(?:\s*\([^)]*\))?\s*)*)"
        r"(?P<vis>public|private|protected)\s+"
        r"(?P<mods>(?:(?:static|final|synchronized)\s+)*)"
        r"(?P<rtype>[\w<>\[\], ?\.]+)\s+"
        r"(?P<name>\w+)\s*\((?P<params>[^)]*)\)\s*"
        r"(?:throws\s+[\w\s,\.]+)?\s*\{",
        flags=re.MULTILINE,
    )
    for match in pattern.finditer(source_code):
        name = match.group("name")
        if class_name and name == class_name:
            continue
        if name in {"if", "for", "while", "switch", "catch"}:
            continue
        open_brace = source_code.find("{", match.end() - 1)
        span = _brace_span(source_code, open_brace)
        if not span:
            continue
        body = source_code[span[0] + 1 : span[1] - 1]
        annotations = [a.strip("@ ") for a in re.findall(r"@(\w+)", match.group("ann") or "")]
        params = _parse_params(match.group("params") or "")
        methods.append(
            JavaMethod(
                name=name,
                return_type=(match.group("rtype") or "void").strip(),
                params=params,
                body=body,
                annotations=annotations,
                visibility=match.group("vis"),
                is_static="static" in (match.group("mods") or ""),
            )
        )
    return _dedupe_methods(methods)


def _dedupe_methods(methods: list[JavaMethod]) -> list[JavaMethod]:
    seen: set[tuple[str, int]] = set()
    out: list[JavaMethod] = []
    for m in methods:
        key = (m.name, len(m.params))
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out


def _parse_params(params: str) -> list[JavaParam]:
    result: list[JavaParam] = []
    params = params.strip()
    if not params:
        return result
    for raw in _split_top_level(params, ","):
        raw = re.sub(r"@\w+(?:\([^)]*\))?", "", raw).strip()
        raw = raw.replace("final ", "").strip()
        if not raw:
            continue
        pieces = raw.split()
        if len(pieces) < 2:
            continue
        name = pieces[-1].replace("...", "").strip()
        java_type = " ".join(pieces[:-1]).replace("...", "[]").strip()
        result.append(JavaParam(java_type=java_type, name=sanitize_ts_identifier(name), ts_type=java_type_to_ts(java_type)))
    return result


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    in_string: str | None = None
    escaped = False
    for ch in text:
        if in_string:
            current.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue
        if ch in {'"', "'"}:
            in_string = ch
            current.append(ch)
            continue
        if ch in "(<[":
            depth += 1
        elif ch in ")>]":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return parts


def java_type_to_ts(java_type: str) -> str:
    t = java_type.strip()
    t = t.replace("final ", "")
    t = re.sub(r"\s+", "", t)
    if t in JAVA_TO_TS_TYPES:
        return JAVA_TO_TS_TYPES[t]
    if t.endswith("[]"):
        inner = java_type_to_ts(t[:-2])
        return f"{inner}[]"
    list_match = re.match(r"(?:List|ArrayList|Set|Collection)<(.+)>", t)
    if list_match:
        return f"{java_type_to_ts(list_match.group(1))}[]"
    map_match = re.match(r"(?:Map|HashMap)<(.+)>", t)
    if map_match:
        return "Record<string, unknown>"
    if t in {"void", "Void"}:
        return "void"
    return "unknown"


def return_type_to_promise(java_type: str) -> str:
    ts = java_type_to_ts(java_type)
    if ts == "void":
        return "Promise<void>"
    return f"Promise<{ts}>"


def _q(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _indent(lines: list[str], spaces: int = 4) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line else "" for line in lines)


def _safe_comment(statement: str) -> str:
    s = statement.strip().replace("*/", "* /")
    if len(s) > 500:
        s = s[:240] + " ... " + s[-240:]
    return f"// MIGRATION_REVIEW: original Java: {s}"


def _split_statements(body: str) -> list[str]:
    # A pragmatic splitter: keeps common Java one-line statements while avoiding semicolons in strings.
    body = body.strip()
    out: list[str] = []
    cur: list[str] = []
    depth = 0
    in_string: str | None = None
    escaped = False
    for ch in body:
        cur.append(ch)
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue
        if ch in {'"', "'"}:
            in_string = ch
            continue
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth = max(0, depth - 1)
        if ch == ";" and depth == 0:
            out.append("".join(cur).strip())
            cur = []
    rem = "".join(cur).strip()
    if rem:
        # Preserve control blocks as one item.
        for line in rem.splitlines():
            if line.strip():
                out.append(line.strip())
    cleaned: list[str] = []
    for item in out:
        item = item.strip()
        if not item or item in {"{", "}"}:
            continue
        cleaned.append(item)
    return cleaned


def _by_to_locator_expr(statement: str, page_ref: str) -> str | None:
    by = re.search(r"By\.(id|name|xpath|cssSelector|className|tagName|linkText|partialLinkText)\s*\(\s*(['\"])(.*?)\2\s*\)", statement)
    if not by:
        return None
    strategy, value = by.group(1), by.group(3)
    expr = playwright_locator_expr(strategy, value).replace("this.page", page_ref)
    return expr


def _replace_java_booleans(expr: str) -> str:
    expr = expr.strip()
    expr = expr.replace("true", "true").replace("false", "false")
    expr = re.sub(r"\bnull\b", "null", expr)
    return expr


def _java_expr_to_ts(expr: str, context: str, known_locators: set[str], page_ref: str) -> str:
    expr = expr.strip().rstrip(";")
    expr = re.sub(r"\.equals\((.*?)\)", r" === \1", expr)
    expr = re.sub(r"\.contains\((.*?)\)", r".includes(\1)", expr)
    expr = re.sub(r"\.trim\(\)", ".trim()", expr)
    expr = re.sub(r"\.toString\(\)", ".toString()", expr)
    # WebElement state methods inside assertions.
    for name in known_locators:
        prefix = f"{name}."
        if prefix in expr:
            locator_ref = f"this.{name}" if context == "main" else name
            expr = expr.replace(f"{name}.isDisplayed()", f"await {locator_ref}.isVisible()")
            expr = expr.replace(f"{name}.isEnabled()", f"await {locator_ref}.isEnabled()")
            expr = expr.replace(f"{name}.isSelected()", f"await {locator_ref}.isChecked()")
            expr = expr.replace(f"{name}.getText()", f"await {locator_ref}.textContent()")
            expr = expr.replace(f"{name}.getAttribute", f"{locator_ref}.getAttribute")
    find_expr = _by_to_locator_expr(expr, page_ref)
    if find_expr and ".getText()" in expr:
        return f"await {find_expr}.textContent()"
    if find_expr and ".isDisplayed()" in expr:
        return f"await {find_expr}.isVisible()"
    return _replace_java_booleans(expr)


def translate_statement(statement: str, *, context: str, known_locators: set[str], page_ref: str = "this.page") -> list[str]:
    s = statement.strip().rstrip(";").strip()
    if not s:
        return []
    if s.startswith("//") or s.startswith("/*"):
        return []
    # Remove simple Java casts.
    s = re.sub(r"\((String|int|Integer|boolean|Boolean|long|Long|double|Double)\)\s*", "", s)

    # Variable declarations: PageObject obj = new PageObject(driver);
    m = re.match(r"(?P<type>[A-Z]\w*)\s+(?P<name>\w+)\s*=\s*new\s+(?P<class>[A-Z]\w*)\s*\((?P<args>.*?)\)$", s)
    if m:
        args = m.group("args").strip()
        name = sanitize_ts_identifier(m.group("name"))
        cls = sanitize_ts_identifier(m.group("class"))
        if args in {"driver", "webDriver", "DriverManager.getDriver()"} or "driver" in args.lower():
            return [f"const {name} = new {cls}({page_ref});"]
        return [f"const {name} = new {cls}({args});"]

    # Primitive declarations.
    m = re.match(r"(?P<type>String|int|Integer|long|Long|double|Double|float|Float|boolean|Boolean|var)\s+(?P<name>\w+)\s*=\s*(?P<expr>.+)$", s)
    if m:
        expr = _java_expr_to_ts(m.group("expr"), context, known_locators, page_ref)
        return [f"const {sanitize_ts_identifier(m.group('name'))} = {expr};"]

    # Generic List/Map declarations.
    m = re.match(r"(?P<type>(?:List|ArrayList|Set|Map|HashMap)<.*?>)\s+(?P<name>\w+)\s*=\s*(?P<expr>.+)$", s)
    if m:
        return [f"const {sanitize_ts_identifier(m.group('name'))}: {java_type_to_ts(m.group('type'))} = [];", _safe_comment(s)]

    # Return statements.
    m = re.match(r"return\s+(.+)$", s)
    if m:
        expr = _java_expr_to_ts(m.group(1), context, known_locators, page_ref)
        return [f"return {expr};"]

    # Assertions.
    for prefix in ("Assert", "Assertions", "AssertJUnit"):
        m = re.match(rf"{prefix}\.assertTrue\((.+)\)$", s)
        if m:
            return [f"expect({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}).toBeTruthy();"]
        m = re.match(rf"{prefix}\.assertFalse\((.+)\)$", s)
        if m:
            return [f"expect({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}).toBeFalsy();"]
        m = re.match(rf"{prefix}\.assertEquals\((.+),\s*(.+)\)$", s)
        if m:
            actual = _java_expr_to_ts(m.group(1), context, known_locators, page_ref)
            expected = _java_expr_to_ts(m.group(2), context, known_locators, page_ref)
            return [f"expect({actual}).toEqual({expected});"]
        m = re.match(rf"{prefix}\.assertNotNull\((.+)\)$", s)
        if m:
            return [f"expect({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}).not.toBeNull();"]

    # Driver navigation/lifecycle.
    m = re.match(r"(?:driver|webDriver)\.get\((.+)\)$", s)
    if m:
        return [f"await {page_ref}.goto(String({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}));"]
    m = re.match(r"(?:driver|webDriver)\.navigate\(\)\.to\((.+)\)$", s)
    if m:
        return [f"await {page_ref}.goto(String({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}));"]
    if re.match(r"(?:driver|webDriver)\.quit\(\)$", s):
        return [f"await {page_ref}.close();"]
    if re.match(r"(?:driver|webDriver)\.close\(\)$", s):
        return [f"await {page_ref}.close();"]
    m = re.match(r"Thread\.sleep\((\d+)\)$", s)
    if m:
        return [f"await {page_ref}.waitForTimeout({m.group(1)});"]

    # driver.findElement(By.xxx()).actions
    find_expr = _by_to_locator_expr(s, page_ref)
    if find_expr:
        if ".click()" in s:
            return [f"await {find_expr}.click();"]
        m = re.search(r"\.sendKeys\((.+)\)", s)
        if m:
            return [f"await {find_expr}.fill(String({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}));"]
        if ".clear()" in s:
            return [f"await {find_expr}.fill('');"]
        if ".submit()" in s:
            return [f"await {find_expr}.press('Enter');"]
        return [_safe_comment(s)]

    # Known locator actions.
    for name in sorted(known_locators, key=len, reverse=True):
        locator_ref = f"this.{name}" if context == "main" else name
        if s == f"{name}.click()":
            return [f"await {locator_ref}.click();"]
        m = re.match(rf"{re.escape(name)}\.sendKeys\((.+)\)$", s)
        if m:
            return [f"await {locator_ref}.fill(String({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)}));"]
        if s == f"{name}.clear()":
            return [f"await {locator_ref}.fill('');"]
        if s == f"{name}.submit()":
            return [f"await {locator_ref}.press('Enter');"]
        m = re.match(rf"String\s+(\w+)\s*=\s*{re.escape(name)}\.getText\(\)$", s)
        if m:
            return [f"const {sanitize_ts_identifier(m.group(1))} = await {locator_ref}.textContent();"]

    # Plain object method calls become awaited. This covers migrated page-object calls in tests.
    m = re.match(r"(?P<obj>\w+)\.(?P<method>\w+)\((?P<args>.*)\)$", s)
    if m and m.group("obj") not in {"System", "log", "logger"}:
        obj = sanitize_ts_identifier(m.group("obj"))
        method = sanitize_ts_identifier(m.group("method"))
        return [f"await {obj}.{method}({m.group('args')});"]

    # this.method(...) calls.
    m = re.match(r"this\.(?P<method>\w+)\((?P<args>.*)\)$", s)
    if m:
        return [f"await this.{sanitize_ts_identifier(m.group('method'))}({m.group('args')});"]

    # Logging conversion.
    m = re.match(r"System\.out\.println\((.*)\)$", s)
    if m:
        return [f"console.log({_java_expr_to_ts(m.group(1), context, known_locators, page_ref)});"]

    return [_safe_comment(s)]


def translate_method_body(method: JavaMethod, *, context: str, known_locators: set[str], page_ref: str) -> list[str]:
    lines: list[str] = []
    statements = _split_statements(method.body)
    for statement in statements:
        translated = translate_statement(statement, context=context, known_locators=known_locators, page_ref=page_ref)
        lines.extend(translated)
    if not lines:
        if java_type_to_ts(method.return_type) == "void":
            lines.append("return;")
        else:
            lines.append("return undefined as unknown as any;")
    # Ensure non-void methods have a return if deterministic translation could not infer one.
    if java_type_to_ts(method.return_type) != "void" and not any(line.strip().startswith("return ") for line in lines):
        lines.append("return undefined as unknown as any;")
    return lines


def _params_ts(method: JavaMethod) -> str:
    return ", ".join(f"{p.name}: {p.ts_type}" for p in method.params)


def _import_path_for_java_import(java_import: str) -> tuple[str, str] | None:
    # Returns class name and TS alias path.
    class_name = java_import.split(".")[-1]
    if java_import.startswith("com.rentacenter.racpad.pages."):
        return class_name, f"@pages/{class_name}"
    if java_import.startswith("com.rentacenter.racpad.apis."):
        return class_name, f"@apis/{class_name}"
    if java_import.startswith("com.rentacenter.racpad.ui_base."):
        return class_name, f"@ui_base/{class_name}"
    return None


def build_main_ts(summary: JavaSummary, source_path: str, source_code: str, target_path: str) -> tuple[str, list[ContentMapping]]:
    class_name = sanitize_ts_identifier(summary.class_name or Path(source_path).stem)
    is_api = "/apis/" in source_path.replace("\\", "/")
    locators = extract_all_locators(source_code)
    known_locators = {sanitize_ts_identifier(l.name) for l in locators}
    methods = extract_java_methods(source_code, summary.class_name)
    content: list[ContentMapping] = []

    imports = ["import { expect, type Locator, type Page } from '@playwright/test';"]
    if not is_api:
        imports.append("import { BasePage } from '@core/BasePage';")
    else:
        imports.append("import { ApiClient } from '@core/api/ApiClient';")

    class_header = f"export class {class_name}" + ("" if is_api else " extends BasePage") + " {"
    lines: list[str] = imports + ["", class_header]
    if is_api:
        lines.append("  private readonly api = new ApiClient();")
        lines.append("")
        lines.append("  async init(): Promise<void> {")
        lines.append("    await this.api.init();")
        lines.append("  }")
    else:
        lines.append("  constructor(page: Page) {")
        lines.append("    super(page);")
        lines.append("  }")
    lines.append("")

    if locators:
        for loc in locators:
            loc_name = sanitize_ts_identifier(loc.name)
            lines.append(f"  get {loc_name}(): Locator {{")
            lines.append(f"    return {loc.playwright_expr};")
            lines.append("  }")
            lines.append("")
            content.append(ContentMapping(source_path, target_path, loc.name, loc_name, "locator", "migrated", f"{loc.strategy}={loc.value}"))

    for method in methods:
        # Skip Java constructors accidentally captured as methods.
        if method.name == summary.class_name:
            continue
        method_name = sanitize_ts_identifier(method.name)
        ret = return_type_to_promise(method.return_type)
        visibility = "private " if method.visibility == "private" else ""
        static = "static " if method.is_static else ""
        lines.append(f"  {visibility}{static}async {method_name}({_params_ts(method)}): {ret} {{")
        body_lines = translate_method_body(method, context="main", known_locators=known_locators, page_ref="this.page")
        lines.append(_indent(body_lines, 4))
        lines.append("  }")
        lines.append("")
        content.append(ContentMapping(source_path, target_path, method.name, method_name, "method", "migrated", "content-level Selenium-to-Playwright translation"))

    if not methods and is_api:
        lines.append("  async dispose(): Promise<void> {")
        lines.append("    await this.api.dispose();")
        lines.append("  }")
        lines.append("")
    lines.append("}")
    return "\n".join(lines), content


def build_test_ts(summary: JavaSummary, source_path: str, source_code: str, target_path: str) -> tuple[str, list[ContentMapping]]:
    class_name = sanitize_ts_identifier(summary.class_name or Path(source_path).stem)
    methods = extract_java_methods(source_code, summary.class_name)
    test_methods = [m for m in methods if "Test" in m.annotations] or methods
    imports: list[str] = ["import { test, expect } from '@core/fixtures';"]
    imported_classes: set[str] = set()
    for java_import in summary.imports:
        mapped = _import_path_for_java_import(java_import)
        if not mapped:
            continue
        class_sym, path = mapped
        # BaseTest is represented by Playwright fixtures; tests do not extend it directly.
        if class_sym == "BaseTest":
            continue
        if class_sym not in imported_classes:
            imports.append(f"import {{ {class_sym} }} from '{path}';")
            imported_classes.add(class_sym)

    lines: list[str] = imports + ["", f"test.describe('{class_name}', () => {{"]
    content: list[ContentMapping] = []
    known_locators: set[str] = set()
    for method in test_methods:
        test_name = sanitize_ts_identifier(method.name)
        lines.append(f"  test('{test_name}', async ({{ page }}) => {{")
        body_lines = translate_method_body(method, context="test", known_locators=known_locators, page_ref="page")
        lines.append(_indent(body_lines, 4))
        lines.append("  });")
        lines.append("")
        content.append(ContentMapping(source_path, target_path, method.name, test_name, "test", "migrated", "content-level TestNG-to-Playwright translation"))
    if not test_methods:
        lines.append("  test('migratedScenario', async ({ page }) => {")
        lines.append("    await page.goto('/');")
        lines.append("  });")
        lines.append("")
    lines.append("});")
    return "\n".join(lines), content


def write_content_mapping_csv(workspace: Path, rows: list[ContentMapping]) -> Path:
    reports = workspace / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    out = reports / "content_mapping.csv"
    existing: dict[tuple[str, str, str], ContentMapping] = {}
    if out.exists():
        with out.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                cm = ContentMapping(
                    source_path=row.get("source_path", ""),
                    target_path=row.get("target_path", ""),
                    java_symbol=row.get("java_symbol", ""),
                    ts_symbol=row.get("ts_symbol", ""),
                    symbol_type=row.get("symbol_type", ""),
                    status=row.get("status", ""),
                    notes=row.get("notes", ""),
                )
                existing[(cm.source_path, cm.symbol_type, cm.java_symbol)] = cm
    for row in rows:
        existing[(row.source_path, row.symbol_type, row.java_symbol)] = row
    fields = ["source_path", "target_path", "symbol_type", "java_symbol", "ts_symbol", "status", "notes"]
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in sorted(existing.values(), key=lambda r: (r.source_path.lower(), r.symbol_type, r.java_symbol.lower())):
            writer.writerow({field: getattr(row, field) for field in fields})
    return out
