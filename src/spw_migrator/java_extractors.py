from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LocatorDef:
    name: str
    strategy: str
    value: str
    playwright_expr: str


def _sanitize_name(name: str) -> str:
    name = re.sub(r"\W+", "_", name).strip("_") or "locator"
    if re.match(r"^\d", name):
        name = f"_{name}"
    return name


def _quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _css_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def playwright_locator_expr(strategy: str, value: str) -> str:
    """Return a Playwright locator expression for a Selenium locator.

    Keep this function Python 3.10 compatible: avoid nested backslashes inside
    f-string expressions because they break parsing on some Python versions.
    """
    s = strategy.lower().strip()
    v = value.strip()
    if s in {"id"}:
        return f"this.page.locator('#{_css_escape(v)}')"
    if s in {"name"}:
        safe_name = v.replace('"', r'\"')
        return "this.page.locator('[name=\"" + safe_name + "\"]')"
    if s in {"css", "cssselector", "css_selector"}:
        return f"this.page.locator({_quote(v)})"
    if s in {"xpath"}:
        return f"this.page.locator({_quote(v)})"
    if s in {"linktext", "link_text"}:
        return f"this.page.getByText({_quote(v)}, {{ exact: true }})"
    if s in {"partiallinktext", "partial_link_text"}:
        return f"this.page.getByText({_quote(v)})"
    if s in {"classname", "class_name"}:
        return f"this.page.locator('.{_css_escape(v)}')"
    if s in {"tagname", "tag_name"}:
        return f"this.page.locator({_quote(v)})"
    return f"this.page.locator({_quote(v)})"


def extract_findby_locators(source_code: str) -> list[LocatorDef]:
    locators: list[LocatorDef] = []
    # @FindBy(id = "username") private WebElement userName;
    pattern = re.compile(
        r"@FindBy\s*\((?P<body>.*?)\)\s*(?:private|public|protected)?\s*(?:static\s+)?(?:final\s+)?(?:WebElement|MobileElement|List\s*<\s*WebElement\s*>)\s+(?P<name>\w+)",
        re.DOTALL,
    )
    for match in pattern.finditer(source_code):
        body = match.group("body")
        name = _sanitize_name(match.group("name"))
        kv = re.search(r"(id|name|xpath|css|cssSelector|className|tagName|linkText|partialLinkText)\s*=\s*\"([^\"]+)\"", body)
        if not kv:
            kv = re.search(r"(id|name|xpath|css|cssSelector|className|tagName|linkText|partialLinkText)\s*=\s*'([^']+)'", body)
        if kv:
            strategy = kv.group(1)
            value = kv.group(2)
            locators.append(LocatorDef(name, strategy, value, playwright_locator_expr(strategy, value)))
    return _dedupe_locators(locators)


def extract_by_locators(source_code: str) -> list[LocatorDef]:
    locators: list[LocatorDef] = []
    # By userName = By.id("username");
    pattern = re.compile(
        r"(?:private|public|protected)?\s*(?:static\s+)?(?:final\s+)?By\s+(?P<name>\w+)\s*=\s*By\.(?P<strategy>id|name|xpath|cssSelector|className|tagName|linkText|partialLinkText)\s*\(\s*(['\"])(?P<value>.*?)\3\s*\)",
        re.DOTALL,
    )
    for match in pattern.finditer(source_code):
        name = _sanitize_name(match.group("name"))
        strategy = match.group("strategy")
        value = match.group("value").strip()
        locators.append(LocatorDef(name, strategy, value, playwright_locator_expr(strategy, value)))
    return _dedupe_locators(locators)


def extract_all_locators(source_code: str) -> list[LocatorDef]:
    return _dedupe_locators(extract_findby_locators(source_code) + extract_by_locators(source_code))


def extract_method_snippets(source_code: str, method_names: list[str], max_chars_each: int = 1200) -> dict[str, str]:
    snippets: dict[str, str] = {}
    for name in method_names:
        match = re.search(
            rf"((?:public|private|protected)\s+(?:static\s+)?[\w<>\[\], ?]+\s+{re.escape(name)}\s*\([^)]*\)\s*\{{)",
            source_code,
        )
        if not match:
            continue
        start = match.start(1)
        brace_start = source_code.find("{", match.end(1) - 1)
        if brace_start < 0:
            continue
        depth = 0
        end = brace_start
        for i in range(brace_start, len(source_code)):
            ch = source_code[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        snippet = source_code[start:end].strip()
        if len(snippet) > max_chars_each:
            snippet = snippet[: max_chars_each // 2] + "\n// ... original method truncated ...\n" + snippet[-max_chars_each // 2 :]
        snippets[name] = snippet
    return snippets


def _dedupe_locators(locators: list[LocatorDef]) -> list[LocatorDef]:
    seen: set[tuple[str, str, str]] = set()
    out: list[LocatorDef] = []
    for item in locators:
        key = (item.name, item.strategy, item.value)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
