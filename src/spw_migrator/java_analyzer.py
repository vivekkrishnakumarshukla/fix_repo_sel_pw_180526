from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

try:
    import javalang
except Exception:  # pragma: no cover
    javalang = None


@dataclass
class JavaSummary:
    package: str | None
    imports: list[str]
    class_name: str | None
    extends: str | None
    methods: list[str]
    fields: list[str]
    annotations: list[str]


def analyze_java(path: Path) -> JavaSummary:
    text = path.read_text(encoding="utf-8", errors="ignore")
    package = None
    imports: list[str] = []
    class_name = None
    extends = None
    methods: list[str] = []
    fields: list[str] = []
    annotations: list[str] = []

    if javalang:
        try:
            tree = javalang.parse.parse(text)
            package = tree.package.name if tree.package else None
            imports = [i.path for i in tree.imports]
            for _, node in tree.filter(javalang.tree.ClassDeclaration):
                if class_name is None:
                    class_name = node.name
                    extends = node.extends.name if node.extends else None
                    annotations.extend([a.name for a in node.annotations])
                    fields.extend([d.declarators[0].name for d in node.fields if d.declarators])
                    methods.extend([m.name for m in node.methods])
        except Exception:
            pass

    if package is None:
        match = re.search(r"package\s+([\w\.]+)\s*;", text)
        package = match.group(1) if match else None
    if not imports:
        imports = re.findall(r"import\s+([\w\.\*]+)\s*;", text)
    if class_name is None:
        match = re.search(r"\bclass\s+(\w+)(?:\s+extends\s+(\w+))?", text)
        if match:
            class_name = match.group(1)
            extends = match.group(2)
    if not methods:
        methods = re.findall(r"(?:public|private|protected)\s+(?:static\s+)?[\w<>\[\], ?]+\s+(\w+)\s*\(", text)
    if not fields:
        fields = re.findall(r"(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?[\w<>\[\], ?]+\s+(\w+)\s*(?:=|;)", text)
    annotations = sorted(set(annotations + re.findall(r"@(\w+)", text)))
    return JavaSummary(package, imports, class_name, extends, sorted(set(methods)), sorted(set(fields)), annotations)


def sanitize_ts_identifier(name: str) -> str:
    name = re.sub(r"\W+", "_", name)
    if re.match(r"^\d", name):
        name = f"_{name}"
    return name
