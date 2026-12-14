"""신뢰하지 않는 프로젝트도 임포트·설치·압축 해제 없이 정적으로만 읽는다."""

import ast
import io
import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from zipfile import ZipFile

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

import config
from src.briefing.bindings import Bindings
from src.briefing.versions import compare, condition

FILES = {
    "requirements.txt",
    "requirements-lock.txt",
    "pyproject.toml",
    "package.json",
    "README.md",
}
SKIP = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "tests",
    "__pycache__",
    "dist",
    "build",
}
IMPORTS = {
    "google.genai": "google-genai",
    "dotenv": "python-dotenv",
    "sklearn": "scikit-learn",
}
ALIASES = {
    "google-genai": ["Gemini", "google-genai"],
    "openai": ["OpenAI", "openai-python"],
}


def sources(archive):
    if archive is None:
        for path in [
            config.ROOT / n for n in sorted(FILES | {"app.py", "config.py"})
        ] + sorted((config.ROOT / "src").rglob("*.py")):
            if (
                path.is_file()
                and path.resolve().is_relative_to(config.ROOT)
                and path.stat().st_size <= 300_000
            ):
                yield path.relative_to(config.ROOT).as_posix(), path.read_bytes()
        return
    if len(archive) > 5_000_000:
        raise ValueError("ZIP은 5MB 이하여야 합니다.")
    with ZipFile(io.BytesIO(archive)) as z:
        if len(z.infolist()) > 2000:
            raise ValueError("ZIP 항목이 너무 많습니다.")
        size = count = 0
        for info in z.infolist():
            path = Path(info.filename.replace(chr(92), "/"))
            if (
                path.is_absolute()
                or ".." in path.parts
                or SKIP.intersection(path.parts)
            ):
                continue
            if path.name not in FILES and path.suffix != ".py":
                continue
            size += info.file_size
            count += 1
            if info.file_size > 300_000 or size > 3_000_000 or count > 300:
                raise ValueError(
                    "정적 분석 범위 초과 · 소스 300개, 개별 300KB, 합계 3MB"
                )
            if len(path.as_posix()) > 400 or re.match(r"^[a-zA-Z]:", path.as_posix()):
                continue
            if info.flag_bits & 1 or info.compress_type not in (0, 8):
                raise ValueError("암호화되지 않은 일반 ZIP을 선택하세요.")
            yield path.as_posix(), z.read(info)


@dataclass
class Dependency:
    expressions: dict = field(default_factory=dict)
    pins: set[str] = field(default_factory=set)
    declarations: list[str] = field(default_factory=list)
    installed: str = ""
    pinned: str = ""
    imports: list[str] = field(default_factory=list)
    calls: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Inventory:
    files: int = 0
    packages: dict[str, Dependency] = field(default_factory=dict)
    readme: set[str] = field(default_factory=set)
    skipped: int = 0

    def dependency(self, name):
        key = canonicalize_name(name)
        if len(key) > 120 or (key not in self.packages and len(self.packages) >= 2000):
            raise ValueError("라이브러리 범위 초과")
        return self.packages.setdefault(key, Dependency())

    def requirement(self, raw, location):
        try:
            req = Requirement(raw.split(" #", 1)[0])
        except InvalidRequirement:
            return
        package = self.dependency(req.name)
        package.declarations.append(f"{location} · {req.name}{req.specifier}")
        for spec in req.specifier:
            if spec.operator == "==" and "*" not in spec.version:
                package.pins.add(spec.version)
                package.pinned = (
                    spec.version if len(package.pins) == 1 and not req.marker else ""
                )

    def python(self, name, source):

        def register(path, location):
            root = path.split(".")[0]
            if root in ("src", "config") or root in sys.stdlib_module_names:
                return None
            package = next(
                (
                    p
                    for mod, p in IMPORTS.items()
                    if path == mod or path.startswith(mod + ".")
                ),
                root,
            )
            dep = self.dependency(package)
            if location not in dep.imports:
                dep.imports.append(location)
            return dep

        Bindings(name, register).visit(ast.parse(source))

    def match_all(self, item):
        text = item["title"][:500] + "\n" + (item.get("summary") or "")[:800]
        names = {
            name.lower(): pkg
            for pkg in self.packages
            for name in ALIASES.get(pkg, [pkg])
        }
        hits = []
        for m in re.finditer(r"(?<![\w-])[a-zA-Z0-9_]+(?:[-.][a-zA-Z0-9_]+)*", text):
            word = m[0].lower()
            key = names.get(word) or names.get(canonicalize_name(word))
            if not key and "." in word:
                key = names.get(word.split(".")[0])
            if key or (
                word
                not in {"versions", "version", "or", "and", "to", "fixed", "in", "from"}
                and condition(text[: m.start()], text[m.end() :])
            ):
                hits.append((m, key))
        groups = {}
        for i, (m, key) in enumerate(hits):
            if not key:
                continue
            end = hits[i + 1][0].start() if i + 1 < len(hits) else len(text)
            tail = text[m.end() : end]
            groups.setdefault(key, []).append(
                (condition(text[: m.start()], tail), m[0] + tail)
            )
        results = []
        for key, clauses in groups.items():
            dep = self.packages[key]
            specs = {s for s, _ in clauses if s}
            spec = next(iter(specs)) if len(specs) == 1 else ""
            words = set(
                re.findall(
                    r"[A-Za-z_]\w*",
                    " ".join(section for _, section in clauses),
                    re.ASCII,
                )
            )
            locations = [
                (api, loc)
                for api in dep.calls
                if api in words
                for loc in dep.calls[api]
            ]
            results.append(
                {
                    "package": key,
                    "installed": dep.installed,
                    "pinned": dep.pinned,
                    "requirements": dep.declarations,
                    "imports": dep.imports,
                    "calls": [f"{api}() · {loc}" for api, loc in locations],
                    "snippets": [
                        f"{loc}   {dep.expressions.get((api, loc), api + '(…)')}"
                        for api, loc in locations
                    ],
                    "readme": key in self.readme,
                    "affected": compare(spec, dep.installed or dep.pinned),
                    "spec": spec,
                }
            )
        return sorted(
            results,
            key=lambda ev: (
                ev["affected"] is True,
                ev["affected"] is None,
                bool(ev["calls"]),
                bool(ev["requirements"]),
            ),
            reverse=True,
        )

    def match(self, item):
        hits = self.match_all(item)
        return hits[0] if hits else None


def scan(archive=None):
    inv = Inventory()
    readme_words = set()
    for path, content in sources(archive):
        name = Path(path).name
        try:
            inv.files += 1
            source = content.decode("utf-8-sig")
            if name == "README.md":
                readme_words.update(re.findall(r"[a-z0-9_-]+", source.lower()))
            elif name.endswith(".py"):
                inv.python(path, source)
            elif name.endswith(".txt"):
                for line, entry in enumerate(source.splitlines(), 1):
                    if entry.strip() and not entry.lstrip().startswith(("#", "-")):
                        inv.requirement(entry, f"{path}:{line}")
            elif name == "pyproject.toml":
                project = tomllib.loads(source).get("project", {})
                for raw in project.get("dependencies", []):
                    inv.requirement(raw, path)
            elif name == "package.json":
                doc = json.loads(source)
                for group in ("dependencies", "devDependencies"):
                    for pkg, spec in doc.get(group, {}).items():
                        dep = inv.dependency(pkg)
                        safe_spec = (
                            spec if re.fullmatch(r"[0-9.*~^<>=| -]{1,60}", spec) else ""
                        )
                        dep.declarations.append(f"{path} · {pkg} {safe_spec}")
                        if re.fullmatch(r"\d+\.\d+\.\d+", spec):
                            dep.pins.add(spec)
                            dep.pinned = spec if len(dep.pins) == 1 else ""
        except (ValueError, SyntaxError, TypeError, AttributeError, RecursionError):
            inv.skipped += 1
    if archive is None:
        for name, dep in inv.packages.items():
            if dep.declarations:
                try:
                    dep.installed = metadata.version(name)
                except metadata.PackageNotFoundError:
                    pass
    inv.readme = set(inv.packages).intersection(readme_words)
    return inv
