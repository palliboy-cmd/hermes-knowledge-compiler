#!/usr/bin/env python3
"""Hermes Knowledge Compiler MVP.

Local, review-first Markdown compiler for an Obsidian-style vault.

The tool intentionally never rewrites existing vault notes. Commands that write
files create new drafts/proposals only, or initialize missing scaffold files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


REQUIRED_FRONTMATTER_KEYS = (
    "hermes_type",
    "title",
    "status",
    "created_at",
    "confidence",
    "source_count",
    "sources",
)

MANAGED_DIRECTORIES = ("raw", "wiki", "drafts", "proposals")
COMPILE_OUTPUT_DIRECTORIES = ("drafts", "proposals")
SOURCE_METADATA_KEYS = ("path", "sha256", "size_bytes", "modified_at")


@dataclass(frozen=True)
class SourceInfo:
    path: Path
    display_path: str
    sha256: str
    size_bytes: int
    modified_at: str


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def timestamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return slug or "untitled"


def title_from_path(path: Path) -> str:
    words = re.sub(r"[_-]+", " ", path.stem).strip()
    return words.title() or "Untitled"


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SystemExit(f"error: {path} is not UTF-8 text") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_info(source: Path, vault: Path) -> SourceInfo:
    stat = source.stat()
    modified = dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone.utc)
    try:
        display_path = source.relative_to(vault).as_posix()
    except ValueError:
        display_path = source.as_posix()
    return SourceInfo(
        path=source,
        display_path=display_path,
        sha256=sha256_file(source),
        size_bytes=stat.st_size,
        modified_at=modified.replace(microsecond=0).isoformat(),
    )


def ensure_inside(root: Path, candidate: Path) -> Path:
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise SystemExit(f"error: path escapes vault: {candidate}") from exc
    return resolved


def safety_error(message: str) -> None:
    raise SystemExit(f"safety error: {message}")


def ensure_managed_directory(vault: Path, relative: str) -> Path:
    directory = vault / relative
    if directory.is_symlink():
        safety_error(f"managed directory must not be a symlink: {directory}")
    ensure_inside(vault, directory)
    if directory.exists() and not directory.is_dir():
        safety_error(f"managed path is not a directory: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        safety_error(f"managed directory must not be a symlink: {directory}")
    ensure_inside(vault, directory)
    return directory


def ensure_output_path(vault: Path, path: Path) -> None:
    if path.is_symlink():
        safety_error(f"output file must not be a symlink: {path}")
    ensure_inside(vault, path)
    ensure_inside(vault, path.parent)


def write_new(vault: Path, path: Path, content: str) -> bool:
    ensure_output_path(vault, path)
    if path.exists():
        return False
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(content)
    except FileExistsError:
        return False
    return True


def create_new(vault: Path, path: Path, content: str) -> Path:
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 1000):
        candidate = path if index == 1 else path.with_name(f"{stem}-{index}{suffix}")
        ensure_output_path(vault, candidate)
        try:
            with candidate.open("x", encoding="utf-8") as handle:
                handle.write(content)
            return candidate
        except FileExistsError:
            continue
    raise SystemExit(f"error: could not find a unique filename near {path}")


def yaml_escape(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sources_yaml(sources: Iterable[SourceInfo], indent: str = "") -> str:
    lines: list[str] = []
    for source in sources:
        lines.extend(
            [
                f"{indent}- path: {yaml_escape(source.display_path)}",
                f"{indent}  sha256: {source.sha256}",
                f"{indent}  size_bytes: {source.size_bytes}",
                f"{indent}  modified_at: {source.modified_at}",
            ]
        )
    return "\n".join(lines)


def frontmatter(values: dict[str, str], sources: list[SourceInfo]) -> str:
    lines = ["---"]
    for key, value in values.items():
        lines.append(f"{key}: {value}")
    lines.append("sources:")
    lines.append(sources_yaml(sources, "  "))
    lines.append("---")
    return "\n".join(lines)


def heading_outline(text: str, limit: int = 24) -> list[str]:
    headings: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            depth = len(match.group(1))
            title = match.group(2).strip()
            headings.append(f"{'  ' * (depth - 1)}- {title}")
            if len(headings) >= limit:
                break
    return headings


def existing_wikilinks(text: str, limit: int = 40) -> list[str]:
    seen: set[str] = set()
    links: list[str] = []
    for match in re.finditer(r"\[\[([^\]|#]+)", text):
        link = match.group(1).strip()
        if link and link not in seen:
            seen.add(link)
            links.append(link)
            if len(links) >= limit:
                break
    return links


def source_stats(text: str) -> tuple[int, int]:
    words = re.findall(r"\b[\w'-]+\b", text)
    return len(words), len(text)


def init_content(kind: str) -> str:
    now = utc_now()
    if kind == "schema":
        return f"""# Hermes Vault Schema

Hermes is a review-first local knowledge compiler for an Obsidian-style vault.

## Safety Rules

- Raw sources are immutable. Put source material in `raw/`.
- Drafts and proposals are the only compiler outputs.
- Existing `wiki/` notes are never overwritten by the compiler.
- Every draft/proposal must include YAML frontmatter, confidence, and source tracking.
- Humans review, edit, and manually publish accepted notes.

## Workflow

1. Add a source to `raw/`.
2. Run `python3 scripts/hermes_knowledge_compiler.py compile <vault> <source>`.
3. Review the generated files in `drafts/` and `proposals/`.
4. Manually copy accepted content into `wiki/`, then add the suggested `index.md`
   and `log.md` entries.
5. Run `lint` before trusting a compiled note.

## Required Frontmatter

Generated Hermes notes must include:

- `hermes_type`
- `title`
- `status`
- `created_at`
- `confidence`
- `source_count`
- `sources` with path, sha256, size, and modified timestamp

Initialized: {now}
"""
    if kind == "index":
        return f"""---
hermes_type: index
title: "Hermes Index"
status: active
created_at: {now}
confidence: high
source_count: 0
sources: []
---

# Hermes Index

Content-oriented catalog of accepted wiki notes.

## Notes

"""
    if kind == "log":
        return f"""---
hermes_type: log
title: "Hermes Log"
status: active
created_at: {now}
confidence: high
source_count: 0
sources: []
---

# Hermes Log

Chronological, append-only record. Suggested entry prefix:

`## [YYYY-MM-DD] action | Title`

"""
    raise ValueError(kind)


def command_init(args: argparse.Namespace) -> int:
    vault = Path(args.vault).resolve()
    vault.mkdir(parents=True, exist_ok=True)

    created: list[Path] = []
    skipped: list[Path] = []
    for relative in MANAGED_DIRECTORIES:
        ensure_managed_directory(vault, relative)

    files = {
        "HERMES.md": init_content("schema"),
        "wiki/index.md": init_content("index"),
        "wiki/log.md": init_content("log"),
    }
    for relative, content in files.items():
        path = vault / relative
        if write_new(vault, path, content):
            created.append(path)
        else:
            skipped.append(path)

    print(f"Initialized Hermes vault at {vault}")
    if created:
        print("Created:")
        for path in created:
            print(f"  {path.relative_to(vault)}")
    if skipped:
        print("Already existed; left untouched:")
        for path in skipped:
            print(f"  {path.relative_to(vault)}")
    return 0


def build_draft(
    *,
    title: str,
    target_path: str,
    confidence: str,
    source: SourceInfo,
    source_text: str,
) -> str:
    now = utc_now()
    words, chars = source_stats(source_text)
    headings = heading_outline(source_text)
    links = existing_wikilinks(source_text)
    fm = frontmatter(
        {
            "hermes_type": "compiled_note_draft",
            "title": yaml_escape(title),
            "status": "review_required",
            "created_at": now,
            "confidence": confidence,
            "source_count": "1",
            "target_path": yaml_escape(target_path),
        },
        [source],
    )

    heading_block = "\n".join(headings) if headings else "- No Markdown headings found."
    link_block = "\n".join(f"- [[{link}]]" for link in links) if links else "- No existing wikilinks found."

    return f"""{fm}

# {title}

> Review-first draft. This file is not published wiki knowledge until a human
> accepts it and manually moves edited content into `wiki/`.

## Source Tracking

- Source: `{source.display_path}`
- SHA-256: `{source.sha256}`
- Size: {source.size_bytes} bytes
- Modified: {source.modified_at}
- Source stats: {words} words, {chars} characters

## Compiler Notes

- Confidence is `{confidence}` because this MVP performs deterministic Markdown
  scaffolding only; it does not autonomously summarize, reconcile, or rewrite.
- Use the source outline below to decide which claims deserve durable wiki notes.
- Keep citations back to source path and hash for every accepted claim.

## Source Outline

{heading_block}

## Existing Wikilinks In Source

{link_block}

## Proposed Note Body

<!-- Human/LLM reviewer writes the accepted synthesis here before publishing. -->

### Summary

TBD after review.

### Durable Claims

- TBD. Add concise claims with source references.

### Cross-References

- TBD. Add `[[wikilinks]]` only after checking target note names.

### Open Questions

- TBD. Add unresolved questions, contradictions, or missing sources.
"""


def build_proposal(
    *,
    title: str,
    target_path: str,
    draft_path: str,
    confidence: str,
    source: SourceInfo,
) -> str:
    now = utc_now()
    today = dt.date.today().isoformat()
    fm = frontmatter(
        {
            "hermes_type": "review_proposal",
            "title": yaml_escape(f"Review Proposal: {title}"),
            "status": "pending_review",
            "created_at": now,
            "confidence": confidence,
            "source_count": "1",
            "draft_path": yaml_escape(draft_path),
            "target_path": yaml_escape(target_path),
        },
        [source],
    )
    index_entry = f"- [[{Path(target_path).stem}]] - compiled from `{source.display_path}`; confidence `{confidence}`."
    log_entry = f"## [{today}] compile | {title}\n\n- Draft: `{draft_path}`\n- Target: `{target_path}`\n- Source: `{source.display_path}` (`{source.sha256[:12]}`)\n- Status: pending human review\n"

    return f"""{fm}

# Review Proposal: {title}

No vault note has been overwritten. This proposal describes manual actions after
review.

## Proposed Operations

- Review and edit `{draft_path}`.
- If accepted, create or update `{target_path}` manually.
- Append the suggested index entry to `wiki/index.md`.
- Append the suggested log entry to `wiki/log.md`.

## Suggested Index Entry

```markdown
{index_entry}
```

## Suggested Log Entry

```markdown
{log_entry}
```

## Review Checklist

- [ ] Source hash matches the source being reviewed.
- [ ] Every durable claim has a source reference.
- [ ] Confidence is honest and visible in frontmatter.
- [ ] Existing notes were checked for contradictions before publishing.
- [ ] No existing vault file was overwritten by the compiler.
"""


def command_compile(args: argparse.Namespace) -> int:
    vault = Path(args.vault).resolve()
    if not vault.exists():
        raise SystemExit(f"error: vault does not exist: {vault}")
    for relative in COMPILE_OUTPUT_DIRECTORIES:
        ensure_managed_directory(vault, relative)

    source_path = Path(args.source)
    if not source_path.is_absolute():
        source_path = (Path.cwd() / source_path).resolve()
    if not source_path.is_file():
        raise SystemExit(f"error: source file does not exist: {source_path}")

    title = args.title or title_from_path(source_path)
    slug = slugify(title)
    target_relative = args.target or f"wiki/{slug}.md"
    ensure_inside(vault, vault / target_relative)

    info = source_info(source_path, vault)
    source_text = read_text(source_path)
    stamp = timestamp()
    draft_path = create_new(
        vault,
        vault / "drafts" / f"{stamp}-{slug}.md",
        build_draft(
            title=title,
            target_path=target_relative,
            confidence=args.confidence,
            source=info,
            source_text=source_text,
        ),
    )
    proposal_path = create_new(
        vault,
        vault / "proposals" / f"{stamp}-{slug}-proposal.md",
        build_proposal(
            title=title,
            target_path=target_relative,
            draft_path=draft_path.relative_to(vault).as_posix(),
            confidence=args.confidence,
            source=info,
        ),
    )

    print("Created review artifacts:")
    print(f"  draft:    {draft_path.relative_to(vault)}")
    print(f"  proposal: {proposal_path.relative_to(vault)}")
    print("No existing vault files were overwritten.")
    return 0


def frontmatter_block(text: str) -> str | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end == -1:
        return None
    return text[4:end]


def frontmatter_has_key(block: str, key: str) -> bool:
    return re.search(rf"^{re.escape(key)}\s*:", block, flags=re.MULTILINE) is not None


def frontmatter_value(block: str, key: str) -> str | None:
    match = re.search(rf"^{re.escape(key)}\s*:\s*(.*?)\s*$", block, flags=re.MULTILINE)
    if not match:
        return None
    return match.group(1).strip().strip('"')


def source_entries(block: str) -> tuple[bool, list[dict[str, str]]]:
    lines = block.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^sources\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        inline_value = match.group(1).strip()
        if inline_value == "[]":
            return True, []
        entries: list[dict[str, str]] = []
        current: dict[str, str] | None = None
        for source_line in lines[index + 1 :]:
            if source_line and not source_line.startswith((" ", "\t")):
                break
            item_match = re.match(r"^\s*-\s+([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$", source_line)
            if item_match:
                current = {item_match.group(1): item_match.group(2).strip().strip('"')}
                entries.append(current)
                continue
            field_match = re.match(r"^\s+([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$", source_line)
            if field_match and current is not None:
                current[field_match.group(1)] = field_match.group(2).strip().strip('"')
        return True, entries
    return False, []


def validate_source_metadata(block: str) -> list[str]:
    errors: list[str] = []
    found_sources, entries = source_entries(block)
    if not found_sources:
        return ["missing frontmatter key `sources`"]

    source_count = frontmatter_value(block, "source_count")
    if source_count == "0" and not entries:
        return []
    if not entries:
        return ["missing tracked source entries under `sources`"]

    for index, entry in enumerate(entries, start=1):
        for key in SOURCE_METADATA_KEYS:
            value = entry.get(key, "").strip()
            if not value:
                errors.append(f"source {index} missing `{key}`")
        sha256 = entry.get("sha256", "").strip()
        if sha256 and not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
            errors.append(f"source {index} has invalid `sha256`")
        size_bytes = entry.get("size_bytes", "").strip()
        if size_bytes and not re.fullmatch(r"\d+", size_bytes):
            errors.append(f"source {index} has invalid `size_bytes`")
    return errors


def lint_file(path: Path) -> list[str]:
    text = read_text(path)
    block = frontmatter_block(text)
    if block is None:
        return ["missing YAML frontmatter block"]
    errors = [f"missing frontmatter key `{key}`" for key in REQUIRED_FRONTMATTER_KEYS if not frontmatter_has_key(block, key)]
    if frontmatter_has_key(block, "sources"):
        errors.extend(validate_source_metadata(block))
    return errors


def hermes_markdown_files(vault: Path) -> Iterable[Path]:
    for relative in ("wiki", "drafts", "proposals"):
        root = vault / relative
        if root.exists():
            yield from sorted(root.rglob("*.md"))


def command_lint(args: argparse.Namespace) -> int:
    vault = Path(args.vault).resolve()
    files = list(hermes_markdown_files(vault))
    failures: list[tuple[Path, list[str]]] = []
    for path in files:
        errors = lint_file(path)
        if errors:
            failures.append((path, errors))

    if not files:
        print("No Hermes markdown files found.")
        return 0
    if not failures:
        print(f"OK: {len(files)} Hermes markdown files passed frontmatter/source checks.")
        return 0

    print(f"FAILED: {len(failures)} of {len(files)} files need attention.")
    for path, errors in failures:
        rel = path.relative_to(vault)
        print(f"\n{rel}")
        for error in errors:
            print(f"  - {error}")
    return 1


def command_search(args: argparse.Namespace) -> int:
    vault = Path(args.vault).resolve()
    query = args.query.lower()
    matches: list[tuple[Path, int, str]] = []
    for path in hermes_markdown_files(vault):
        text = read_text(path)
        for line_number, line in enumerate(text.splitlines(), start=1):
            if query in line.lower():
                matches.append((path, line_number, line.strip()))
                break
    for path, line_number, line in matches[: args.limit]:
        print(f"{path.relative_to(vault)}:{line_number}: {line}")
    if len(matches) > args.limit:
        print(f"... {len(matches) - args.limit} more")
    return 0


def command_status(args: argparse.Namespace) -> int:
    vault = Path(args.vault).resolve()
    proposals = sorted((vault / "proposals").glob("*.md")) if (vault / "proposals").exists() else []
    drafts = sorted((vault / "drafts").glob("*.md")) if (vault / "drafts").exists() else []
    print(f"Vault: {vault}")
    print(f"Drafts: {len(drafts)}")
    print(f"Proposals: {len(proposals)}")
    for path in proposals[-args.limit :]:
        print(f"  {path.relative_to(vault)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hermes review-first Markdown knowledge compiler.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    init = subcommands.add_parser("init", help="Create a Hermes vault scaffold without overwriting files.")
    init.add_argument("vault", help="Vault directory.")
    init.set_defaults(func=command_init)

    compile_cmd = subcommands.add_parser("compile", help="Create a tracked draft and proposal from one source.")
    compile_cmd.add_argument("vault", help="Vault directory.")
    compile_cmd.add_argument("source", help="UTF-8 Markdown/text source file.")
    compile_cmd.add_argument("--title", help="Draft title. Defaults to source filename.")
    compile_cmd.add_argument("--target", help="Relative target wiki path. Defaults to wiki/<title-slug>.md.")
    compile_cmd.add_argument("--confidence", choices=("low", "medium", "high"), default="low")
    compile_cmd.set_defaults(func=command_compile)

    lint = subcommands.add_parser("lint", help="Check Hermes frontmatter and source tracking.")
    lint.add_argument("vault", help="Vault directory.")
    lint.set_defaults(func=command_lint)

    search = subcommands.add_parser("search", help="Simple local substring search; no vector database.")
    search.add_argument("vault", help="Vault directory.")
    search.add_argument("query", help="Search query.")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=command_search)

    status = subcommands.add_parser("status", help="Show draft/proposal counts.")
    status.add_argument("vault", help="Vault directory.")
    status.add_argument("--limit", type=int, default=5)
    status.set_defaults(func=command_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
