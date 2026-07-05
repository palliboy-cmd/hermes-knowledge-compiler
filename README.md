# Hermes Knowledge Compiler

Local, review-first Markdown knowledge compiler for an Obsidian-style vault.

Primary starting source: Andrej Karpathy's "LLM Wiki" gist:
https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f

Hermes keeps the useful shape of that idea: immutable raw sources, a compiled
Markdown wiki, schema/workflow instructions, an index, and a chronological log.
This MVP is intentionally safer than an autonomous wiki maintainer: it creates
drafts and review proposals only.

## Constraints

- No vector database.
- No background daemon.
- No autonomous rewriting.
- No direct overwrite of existing vault files.
- Proposed patches/drafts only.
- Source tracking required.
- Confidence/frontmatter required.
- Simple CLI + Markdown + Python standard library only.

## Layout

```text
hermes-knowledge-compiler/
├── README.md
├── docs/
│   └── hermes-knowledge-compiler.md
└── scripts/
    └── hermes_knowledge_compiler.py
```

Initialized vaults use this shape:

```text
hermes-vault/
├── HERMES.md
├── raw/
├── wiki/
│   ├── index.md
│   └── log.md
├── drafts/
└── proposals/
```

## CLI

```bash
python3 scripts/hermes_knowledge_compiler.py --help
```

Initialize a vault:

```bash
python3 scripts/hermes_knowledge_compiler.py init hermes-vault
```

Compile one UTF-8 Markdown/text source into review artifacts:

```bash
python3 scripts/hermes_knowledge_compiler.py compile hermes-vault hermes-vault/raw/source.md \
  --title "Source Title" \
  --confidence low
```

Lint generated Hermes Markdown:

```bash
python3 scripts/hermes_knowledge_compiler.py lint hermes-vault
```

Search with local substring search:

```bash
python3 scripts/hermes_knowledge_compiler.py search hermes-vault "Obsidian"
```

Show pending artifacts:

```bash
python3 scripts/hermes_knowledge_compiler.py status hermes-vault
```

## Smoke Test

From this project root:

```bash
python3 -m py_compile scripts/hermes_knowledge_compiler.py

tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/raw"
printf '# Review Source\n\nThis source references [[Hermes]] and [[Obsidian]].\n\n## Decision\n\nDrafts stay separate from accepted wiki notes.\n' > "$tmpdir/vault/raw/review-source.md"

python3 scripts/hermes_knowledge_compiler.py init "$tmpdir/vault"
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/review-source.md" --title "Review Source" --confidence low
python3 scripts/hermes_knowledge_compiler.py lint "$tmpdir/vault"
python3 scripts/hermes_knowledge_compiler.py search "$tmpdir/vault" "Obsidian"
python3 scripts/hermes_knowledge_compiler.py status "$tmpdir/vault"
```

Expected result: init creates `HERMES.md`, `wiki/index.md`, and `wiki/log.md`;
compile creates one draft and one proposal; lint passes; search finds the draft;
status reports one draft and one proposal.

## Safety Checks

These checks use temporary directories only.

Reject a symlinked `drafts/` directory:

```bash
tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/raw" "$tmpdir/outside"
printf '# Source\n' > "$tmpdir/vault/raw/source.md"
python3 scripts/hermes_knowledge_compiler.py init "$tmpdir/vault"
rm -rf "$tmpdir/vault/drafts"
ln -s "$tmpdir/outside" "$tmpdir/vault/drafts"
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/source.md" --title Source
find "$tmpdir/outside" -type f
```

Expected result: compile fails with a safety error and `find` prints no files.

Reject a symlinked `proposals/` directory:

```bash
tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/raw" "$tmpdir/outside"
printf '# Source\n' > "$tmpdir/vault/raw/source.md"
python3 scripts/hermes_knowledge_compiler.py init "$tmpdir/vault"
rm -rf "$tmpdir/vault/proposals"
ln -s "$tmpdir/outside" "$tmpdir/vault/proposals"
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/source.md" --title Source
find "$tmpdir/outside" -type f
```

Expected result: compile fails with a safety error and `find` prints no files.

Reject an escaping target path:

```bash
tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/raw"
printf '# Source\n' > "$tmpdir/vault/raw/source.md"
python3 scripts/hermes_knowledge_compiler.py init "$tmpdir/vault"
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/source.md" --target ../escape.md
```

Expected result: compile fails before creating draft/proposal output.

Repeated compile keeps existing output and creates suffixed files:

```bash
tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/raw"
printf '# Source\n' > "$tmpdir/vault/raw/source.md"
python3 scripts/hermes_knowledge_compiler.py init "$tmpdir/vault"
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/source.md" --title Source
python3 scripts/hermes_knowledge_compiler.py compile "$tmpdir/vault" "$tmpdir/vault/raw/source.md" --title Source
find "$tmpdir/vault/drafts" "$tmpdir/vault/proposals" -type f | sort
```

Expected result: the second run creates additional `-2` draft/proposal files
when the timestamp collides, without overwriting the first run.

Lint catches incomplete source tracking:

```bash
tmpdir=$(mktemp -d)
mkdir -p "$tmpdir/vault/wiki"
printf '%s\n' '---' 'hermes_type: compiled_note_draft' 'title: Bad' 'status: review_required' 'created_at: 2026-07-05T00:00:00+00:00' 'confidence: low' 'source_count: 1' 'sources:' '  - path: raw/source.md' '---' '# Bad' > "$tmpdir/vault/wiki/bad.md"
python3 scripts/hermes_knowledge_compiler.py lint "$tmpdir/vault"
```

Expected result: lint fails and reports missing `sha256`, `size_bytes`, and
`modified_at`.

## Documentation

See [docs/hermes-knowledge-compiler.md](docs/hermes-knowledge-compiler.md) for
the design split between Karpathy's original idea, Hermes interpretation,
community additions, and the proposed Hermes-specific implementation.
