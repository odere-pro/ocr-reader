"""Lint Markdown files against the mechanical style rules S1, S2, S4, S5, S8, ADR and SKILL.

Usage: uv run python .claude/skills/ocr-docs/scripts/style_lint.py FILE...
       [--rules S1,S2,S4,S5,S8,ADR,SKILL] [--allow TERM ...]
The rules are defined in `docs/STYLE.md`.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ALL_RULES = ("S1", "S2", "S4", "S5", "S8", "ADR", "SKILL")
MAX_WORDS = 25
MAX_PROSE_LINES = 3
CODE_WITHIN_LINES = 40
STALE_TERMS = (
    "text_model",
    "vision_model",
    "vision_fallback",
    "v1.1",
    "profiles.toml",
    "profiles_dir",
    "ocr_bench",
    "benchmarks/",
    "docs/experiments/",
    "ocr_reader.devtools",
    "devtools/",
    "annual report",
    "BoundedSemaphore",
    "create_mcp_server",
    "planned",
)

FENCE_RE = re.compile(r"^(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^#{1,6}(\s|$)")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
CODE_SPAN_RE = re.compile(r"(`+).+?\1")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
GIT_REF_RE = re.compile(r"git\s+show\s+[0-9a-fA-F]{4,40}:\S+")
DIRECTIVE_RE = re.compile(r"<!--\s*style-lint:\s*off\s+([^>]*?)\s*-->", re.IGNORECASE)


@dataclass
class Line:
    no: int
    raw: str
    text: str  # raw line with HTML comments removed (raw inside code blocks)
    kind: str  # blank, meta, comment, code, heading, table, quote, list, cont, prose
    opens_fence: bool = False


def strip_comments(raw: str, in_comment: bool) -> tuple[str, bool]:
    """Remove HTML comment text from one line. Return the rest and the carried state."""
    out: list[str] = []
    pos = 0
    while pos < len(raw):
        if in_comment:
            end = raw.find("-->", pos)
            if end < 0:
                return "".join(out), True
            pos, in_comment = end + 3, False
        else:
            start = raw.find("<!--", pos)
            if start < 0:
                out.append(raw[pos:])
                break
            out.append(raw[pos:start])
            pos, in_comment = start + 4, True
    return "".join(out), in_comment


class Scanner:
    """Classify Markdown lines one at a time."""

    def __init__(self) -> None:
        self.in_front_matter = False
        self.fence = ""
        self.in_comment = False
        self.in_list = False

    def feed(self, no: int, raw: str) -> Line:
        if self.in_front_matter:
            self.in_front_matter = raw.strip() not in ("---", "...")
            return Line(no, raw, raw, "meta")
        if no == 1 and raw.strip() == "---":
            self.in_front_matter = True
            return Line(no, raw, raw, "meta")
        if self.fence:
            return self._in_code(no, raw)
        if not self.in_comment:
            match = FENCE_RE.match(raw.lstrip())
            if match:
                self.fence = match.group(1)
                return Line(no, raw, raw, "code", opens_fence=True)
        return self._markdown(no, raw)

    def _in_code(self, no: int, raw: str) -> Line:
        stripped = raw.strip()
        if stripped and stripped == self.fence[0] * len(stripped) and len(stripped) >= len(self.fence):
            self.fence = ""
        return Line(no, raw, raw, "code")

    def _markdown(self, no: int, raw: str) -> Line:
        text, self.in_comment = strip_comments(raw, self.in_comment)
        if not raw.strip():
            self.in_list = False
            return Line(no, raw, text, "blank")
        if not text.strip():
            return Line(no, raw, text, "comment")
        return Line(no, raw, text, self._kind(text))

    def _kind(self, text: str) -> str:
        stripped = text.lstrip()
        if HEADING_RE.match(text):
            self.in_list = False
            return "heading"
        if stripped.startswith("|"):
            self.in_list = False
            return "table"
        if stripped.startswith(">"):
            return "quote"
        if LIST_RE.match(text):
            self.in_list = True
            return "list"
        if text[0] in " \t" and self.in_list:
            return "cont"
        self.in_list = False
        return "prose"


def scan(lines: list[str]) -> list[Line]:
    scanner = Scanner()
    return [scanner.feed(no, raw) for no, raw in enumerate(lines, 1)]


def disabled_rules(lines: list[str]) -> set[str]:
    """Read off directives from real HTML comments only, never from fences or code spans."""
    off: set[str] = set()
    for line in scan(lines):
        if line.kind in ("code", "meta"):
            continue
        for match in DIRECTIVE_RE.finditer(CODE_SPAN_RE.sub("", line.raw)):
            off.update(part.strip().upper() for part in match.group(1).split(",") if part.strip())
    if "ALL" in off:
        off.update(ALL_RULES)
    return off


def rel_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return "/" + resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


# ---------------------------------------------------------------- S1


def units(lines: list[Line]) -> list[tuple[int, str]]:
    """Group lines into paragraphs and list items. Return (start line, text)."""
    found: list[tuple[int, str]] = []
    current: list[str] = []
    start = 0
    for line in lines:
        if line.kind == "prose" and current and not current[0].startswith("\0"):
            current.append(line.text.strip())
            continue
        if line.kind == "cont" and current:
            current.append(line.text.strip())
            continue
        if current:
            found.append((start, " ".join(current).lstrip("\0")))
            current = []
        if line.kind == "prose":
            start, current = line.no, [line.text.strip()]
        elif line.kind == "list":
            start, current = line.no, ["\0" + LIST_RE.sub("", line.text, count=1).strip()]
    if current:
        found.append((start, " ".join(current).lstrip("\0")))
    return found


def word_count(sentence: str) -> int:
    return len(sentence.split())


def clean_for_words(text: str) -> str:
    text = LINK_RE.sub(r"\1", text)
    return CODE_SPAN_RE.sub("X", text)


def check_s1(path: str, lines: list[Line]) -> list[str]:
    out = []
    for start, text in units(lines):
        for sentence in SENTENCE_SPLIT_RE.split(clean_for_words(text)):
            count = word_count(sentence)
            if count > MAX_WORDS:
                out.append(f"{path}:{start}: S1 sentence has {count} words (max {MAX_WORDS})")
    return out


# ---------------------------------------------------------------- S2


def check_s2(path: str, lines: list[Line]) -> list[str]:
    out = []
    run_start, run_len = 0, 0
    for line in [*lines, Line(0, "", "", "blank")]:
        if line.kind == "prose":
            if run_len == 0:
                run_start = line.no
            run_len += 1
            continue
        if run_len > MAX_PROSE_LINES:
            out.append(f"{path}:{run_start}: S2 prose block of {run_len} lines (max {MAX_PROSE_LINES}), use a list")
        run_len = 0
    return out


# ---------------------------------------------------------------- S4 and S5


def s4_applies(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    if name == "README.md":
        return True
    in_docs = "/docs/" in rel and rel.endswith(".md")
    return in_docs and "/docs/adr/" not in rel


def front_matter_size(lines: list[Line]) -> int:
    """Lines of the leading YAML frontmatter with both fences, else 0. Machine data, so S4 and S5 skip it."""
    return next((i for i, line in enumerate(lines) if line.kind != "meta"), len(lines))


def check_s4(path: str, rel: str, lines: list[Line]) -> list[str]:
    if not s4_applies(rel):
        return []
    first = next((line.no for line in lines if line.opens_fence), None)
    if first is None:
        if rel.endswith("/README.md"):
            return [f"{path}:1: S4 README has no code block (quickstart first)"]
        return []
    if first - front_matter_size(lines) > CODE_WITHIN_LINES:
        limit = CODE_WITHIN_LINES + front_matter_size(lines)
        return [f"{path}:{first}: S4 first code block at line {first} (must start within line {limit})"]
    return []


def line_cap(rel: str) -> int | None:
    name = rel.rsplit("/", 1)[-1]
    if name == "README.md":
        return 150
    if name == "AGENTS.md":
        return 40
    if "/docs/adr/" in rel and name.endswith(".md"):
        return 60
    if name == "SKILL.md" and "/skills/" in rel:
        return 60
    if "/docs/" in rel and name.endswith(".md"):
        return 120
    return None


def check_s5(path: str, rel: str, lines: list[Line]) -> list[str]:
    cap = line_cap(rel)
    counted = len(lines) - front_matter_size(lines)
    if cap is not None and counted > cap:
        return [f"{path}:1: S5 file has {counted} lines (max {cap})"]
    return []


# ---------------------------------------------------------------- S8


def check_s8(path: str, lines: list[Line], allow: set[str]) -> list[str]:
    terms = [t for t in STALE_TERMS if t.lower() not in allow]
    patterns = [(t, re.compile(r"\bplanned\b" if t == "planned" else re.escape(t), re.IGNORECASE)) for t in terms]
    out = []
    for line in lines:
        if line.kind in ("meta", "comment", "blank"):
            continue
        text = GIT_REF_RE.sub(" ", line.text)
        out.extend(f"{path}:{line.no}: S8 stale term '{t}'" for t, pat in patterns if pat.search(text))
    return out


# ---------------------------------------------------------------- ADR

ADR_FILE_RE = re.compile(r"/docs/adr/\d{4}-[^/]+\.md$")
ADR_HEADINGS = ["Status", "Context", "Decision", "Consequences"]
ADR_BANNED = (
    ("repo path", re.compile(r"`[^`\s]*(?:/|\.(?:py|toml|md|json|ya?ml)\b)[^`\s]*`")),
    ("line reference", re.compile(r"\b[\w.-]+\.[a-z]+:\d+")),
    ("git reference", re.compile(r"\bgit show\b")),
    ("commit hash", re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")),
)


def check_adr(path: str, rel: str, lines: list[Line]) -> list[str]:
    """Nygard headings only, and no project specifics, so a refactor never makes a decision record stale."""
    if not ADR_FILE_RE.search(rel):
        return []
    out = []
    headings = [m.group(1).strip() for line in lines if (m := re.match(r"##\s+(.+)", line.text))]
    if headings != ADR_HEADINGS:
        out.append(f"{path}:1: ADR headings {headings} (need {', '.join(ADR_HEADINGS)} in order)")
    for line in lines:
        if line.kind in ("meta", "comment", "blank"):
            continue
        hits = [label for label, pat in ADR_BANNED if pat.search(line.text)]
        out.extend(f"{path}:{line.no}: ADR {label} (no project specifics)" for label in hits)
    return out


# ---------------------------------------------------------------- SKILL

SKILL_FILE_RE = re.compile(r"/skills/([^/]+)/SKILL\.md$")
SKILL_BANNED = {"disable-model-invocation": "true", "user-invocable": "false"}  # both ways stay on


def front_matter(raw_lines: list[str]) -> dict[str, str]:
    if not raw_lines or raw_lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for raw in raw_lines[1:]:
        if raw.strip() == "---":
            break
        key, sep, value = raw.partition(":")
        if sep and not raw.startswith((" ", "\t")):
            fields[key.strip()] = value.strip().strip("'\"")
    return fields


def check_skill(path: str, rel: str, raw_lines: list[str]) -> list[str]:
    """A skill is started by Claude from its description and by a person as /name, so neither switch is off."""
    match = SKILL_FILE_RE.search(rel)
    if not match:
        return []
    fields = front_matter(raw_lines)
    out = [f"{path}:1: SKILL sets {k}: {v} (keep it auto- and user-invocable)" for k, v in SKILL_BANNED.items()
           if fields.get(k, "").lower() == v]  # fmt: skip
    if fields.get("name") != match.group(1):
        out.append(f"{path}:1: SKILL name {fields.get('name')!r} must equal its folder {match.group(1)!r}")
    if "Use " not in fields.get("description", ""):
        out.append(f"{path}:1: SKILL description needs a 'Use when ...' trigger")
    if "argument-hint" not in fields:
        out.append(f"{path}:1: SKILL needs an argument-hint for /{match.group(1)}")
    return out


# ---------------------------------------------------------------- driver


def lint_file(path: Path, rules: set[str], allow: set[str]) -> list[str]:
    label = str(path)
    try:
        raw_lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [f"{label}:0: S0 cannot read file ({exc.__class__.__name__})"]
    rules = rules - disabled_rules(raw_lines)
    rel = rel_path(path)
    lines = scan(raw_lines)
    out: list[str] = []
    if "S1" in rules:
        out += check_s1(label, lines)
    if "S2" in rules:
        out += check_s2(label, lines)
    if "S4" in rules:
        out += check_s4(label, rel, lines)
    if "S5" in rules:
        out += check_s5(label, rel, lines)
    if "S8" in rules:
        out += check_s8(label, lines, allow)
    if "ADR" in rules:
        out += check_adr(label, rel, lines)
    return out + (check_skill(label, rel, raw_lines) if "SKILL" in rules else [])


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lint Markdown against style rules S1, S2, S4, S5, S8, ADR, SKILL.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--rules", default=",".join(ALL_RULES), help="comma list, default all")
    parser.add_argument("--allow", nargs="*", action="extend", default=[], help="stale terms to allow")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    rules = {r.strip().upper() for r in args.rules.split(",") if r.strip()}
    allow = {t.lower() for t in args.allow}
    findings: list[str] = []
    for path in args.files:
        findings += lint_file(path, rules, allow)
    for finding in findings:
        print(finding)
    print(f"{len(findings)} findings in {len(args.files)} files")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
