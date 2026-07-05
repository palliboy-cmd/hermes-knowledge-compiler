# Hermes Knowledge Compiler

Safe, review-first MVP for a local Obsidian-style knowledge vault.

Primary starting source: Andrej Karpathy's "LLM Wiki" gist:
https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f

This implementation intentionally uses only local files, Markdown, and Python.
It has no vector database, no daemon, no autonomous rewriting, and no direct
overwrite path for existing vault notes.

---

## 1. Karpathy's Original Idea

Karpathy describes a personal knowledge base pattern that differs from ordinary
RAG. Instead of re-reading raw documents at query time and reconstructing the
same synthesis repeatedly, an LLM incrementally maintains a persistent Markdown
wiki. The wiki becomes a compounding artifact: summaries, entity pages,
contradictions, cross-references, and synthesis are already written down and can
be improved as new sources arrive.

The original architecture has three layers:

- **Raw sources**: immutable articles, papers, files, images, and other source
  material. The LLM reads these but does not modify them.
- **Wiki**: generated Markdown notes with summaries, concepts, entities,
  comparisons, overviews, and cross-links.
- **Schema**: instructions for the agent, such as `AGENTS.md` or `CLAUDE.md`,
  that define conventions and workflows.

The core operations are:

- **Ingest**: read a curated source and integrate it into the wiki.
- **Query**: answer questions from the compiled wiki and optionally file useful
  answers back into it.
- **Lint**: periodically check for contradictions, stale claims, missing links,
  orphan pages, and source gaps.

Karpathy also emphasizes two navigation files:

- `index.md`: content-oriented catalog for finding relevant pages.
- `log.md`: chronological, append-only record of ingests, queries, and lint
  passes.

His note says this can work at moderate scale with Markdown and an index file,
without embedding or vector infrastructure.

## 2. Hermes Interpretation

Hermes keeps the raw-source -> wiki -> schema shape, but changes ownership and
write behavior for safety.

The original idea lets the LLM maintain the wiki directly. Hermes treats the
wiki as a reviewed publication layer instead:

- The compiler may create **drafts**.
- The compiler may create **review proposals**.
- The compiler may initialize missing scaffold files.
- The compiler must not overwrite accepted wiki notes.
- A human reviewer accepts, edits, and manually publishes durable notes.

This makes Hermes closer to a local "knowledge compiler" than an autonomous
wiki maintainer. It still supports compounding knowledge, but the accumulation
step has an explicit review gate.

The important Hermes shift is:

> Sources are immutable, drafts are provisional, proposals are reviewable, and
> accepted wiki notes are human-published.

## 3. Community Additions

The gist comment thread contains several implementation ideas. They are not
primary requirements for this MVP, and they are not incorporated as dependencies.
They are useful later-design signals:

- MCP-served Markdown vaults and federated agent memory.
- Section-level expansion/search to reduce token use.
- Typed ontology or edge schemas to limit relationship drift.
- Separate author/reviewer roles and deterministic lint gates.
- Append-only decision history so agents do not retry known dead ends.

Hermes deliberately leaves these out of the first implementation. The MVP stays
plain files plus a local Python CLI.

## 4. Proposed Hermes-Specific Implementation

### Vault Layout

```text
hermes-vault/
├── HERMES.md          # local schema/workflow instructions
├── raw/               # immutable user-curated sources
├── wiki/
│   ├── index.md       # reviewed content catalog
│   └── log.md         # reviewed chronological log
├── drafts/            # compiler-created, review-required notes
└── proposals/         # compiler-created publication proposals
```

### CLI

The MVP CLI lives at:

```bash
python3 scripts/hermes_knowledge_compiler.py
```

Initialize a vault:

```bash
python3 scripts/hermes_knowledge_compiler.py init hermes-vault
```

Compile one source into review artifacts:

```bash
python3 scripts/hermes_knowledge_compiler.py compile hermes-vault hermes-vault/raw/source.md \
  --title "Source Title" \
  --confidence low
```

Check required frontmatter and source tracking:

```bash
python3 scripts/hermes_knowledge_compiler.py lint hermes-vault
```

Search accepted wiki/drafts/proposals with simple local substring search:

```bash
python3 scripts/hermes_knowledge_compiler.py search hermes-vault "reported date"
```

Show pending review artifacts:

```bash
python3 scripts/hermes_knowledge_compiler.py status hermes-vault
```

### Review-First Behavior

`compile` reads one UTF-8 Markdown/text source and creates two new files:

- `drafts/YYYYMMDD-HHMMSS-title.md`
- `proposals/YYYYMMDD-HHMMSS-title-proposal.md`

The draft includes:

- YAML frontmatter.
- `confidence`.
- tracked source path.
- source SHA-256 hash.
- source size and modified timestamp.
- source outline.
- detected existing `[[wikilinks]]`.
- empty sections for reviewed synthesis, durable claims, cross-references, and
  open questions.

The proposal includes:

- the intended `wiki/` target path.
- a suggested `wiki/index.md` entry.
- a suggested `wiki/log.md` entry.
- a review checklist.

The compiler never edits the target wiki note, `index.md`, or `log.md` during
compile. Publication remains a manual review step.

### Required Frontmatter

Generated Hermes Markdown files must include:

```yaml
---
hermes_type: compiled_note_draft
title: "Example"
status: review_required
created_at: 2026-07-05T12:00:00+00:00
confidence: low
source_count: 1
sources:
  - path: "raw/example.md"
    sha256: "..."
    size_bytes: 1234
    modified_at: 2026-07-05T12:00:00+00:00
---
```

`confidence` is intentionally required even when confidence is low. Low
confidence is acceptable; hidden confidence is not.

### Safety Guarantees

- No vector database.
- No background daemon.
- No autonomous rewriting.
- No direct overwrite of existing vault files.
- No hidden source state outside Markdown frontmatter and file hashes.
- No network dependency.
- No dependencies beyond Python standard library.

### MVP Boundary

This CLI does not summarize sources by itself. That is intentional. It prepares
reviewable scaffolding and source-tracked proposals so a human and an LLM can
collaborate safely inside the vault without silent publication.

Future additions can include stronger deterministic linting, link integrity
checks, source manifests, contradiction reports, and optional section-level
search. Those should remain review-first unless the safety model is explicitly
changed.
