"""Load versioned Markdown runbooks and preserve exact source coordinates."""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNBOOKS = ROOT / "data" / "runbooks"
LATEST = date.max
SLUG = re.compile(r"[a-z][a-z0-9-]*")
HEADING = re.compile(r"## (.+?) \[([a-z][a-z0-9-]*)\]")


@dataclass(frozen=True)
class Passage:
    document: str
    title: str
    effective: date
    section: str
    heading: str
    source: str
    first_line: int
    last_line: int
    quote: str

    @property
    def id(self) -> str:
        return f"{self.document}@{self.effective}#{self.section}"

    @property
    def search_text(self) -> str:
        return f"{self.title} | {self.heading}\n{self.quote}"


@dataclass(frozen=True)
class Corpus:
    passages: tuple[Passage, ...]
    sources: dict[str, str]

    @classmethod
    def load(cls, directory: Path = RUNBOOKS) -> "Corpus":
        passages = []
        sources = {}
        versions = set()
        for path in sorted(directory.glob("*.md")):
            source = path.read_text(encoding="utf-8")
            title, document, effective, sections = parse(source, path.name)
            if (document, effective) in versions:
                raise ValueError(f"Duplicate version of {document} on {effective}")
            versions.add((document, effective))
            sources[path.name] = source
            for section, heading, first, last, quote in sections:
                passages.append(
                    Passage(document, title, effective, section, heading, path.name, first, last, quote)
                )
        if not passages:
            raise ValueError(f"No runbook sections in {directory}")
        return cls(tuple(passages), sources)

    def active(self, as_of: date) -> tuple[Passage, ...]:
        versions: dict[str, date] = {}
        for item in self.passages:
            if item.effective <= as_of:
                versions[item.document] = max(item.effective, versions.get(item.document, date.min))
        return tuple(item for item in self.passages if item.effective == versions.get(item.document))


def parse(source: str, filename: str) -> tuple[
    str, str, date, list[tuple[str, str, int, int, str]]
]:
    lines = source.splitlines()
    if len(lines) < 6 or not (
        lines[0].startswith("# ") and lines[1].startswith("id: ") and lines[2].startswith("effective: ")
    ):
        raise ValueError(f"{filename}: invalid runbook header")
    title = lines[0][2:].strip()
    document = lines[1][4:].strip()
    effective = date.fromisoformat(lines[2][11:].strip())
    if not title or not SLUG.fullmatch(document):
        raise ValueError(f"{filename}: invalid runbook title or id")
    sections = []
    seen = set()
    index = 3
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        heading = HEADING.fullmatch(lines[index])
        if heading is None:
            raise ValueError(f"{filename}:{index + 1}: expected a section heading")
        name, section = heading.groups()
        if section in seen:
            raise ValueError(f"{filename}: duplicate section {section}")
        seen.add(section)
        start = index + 1
        index = start
        while index < len(lines) and not lines[index].startswith("## "):
            index += 1
        end = index
        while end > start and not lines[end - 1].strip():
            end -= 1
        quote = "\n".join(lines[start:end])
        if not quote.strip():
            raise ValueError(f"{filename}: empty section {section}")
        sections.append((section, name, start + 1, end, quote))
    if not sections:
        raise ValueError(f"{filename}: runbook has no sections")
    return title, document, effective, sections
