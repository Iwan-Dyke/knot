# Prepare an open-source release

Use these checks for a candidate release. The [contributor guide](../CONTRIBUTING.md)
covers prerequisites and browser setup. The [historical results](#historical-verification)
apply only to the versions they describe.

## Release boundary

Distribute KNOT's MIT-licensed tool, generic schemas, synthetic examples, reusable
tests and public documentation. Keep datasets, source documents, assertions,
reviews, grants, local configuration, generated snapshots and research results in
owner-controlled storage. Check [licence scope](../LICENSE_SCOPE.txt) and
[third-party notices](../THIRD_PARTY_NOTICES.txt) against the actual artifacts.

Review the intended commit and its history. Ignoring or moving a file does not
remove earlier copies. Use the [security policy](../SECURITY.md) if you discover
a disclosure. No build or verification command below publishes anything.

## Prepare a clean code checkout

Choose a destination outside the checkout that does not already exist.

```sh
uv sync --locked
uv run --locked just export-code ../knot-code
```

The [exporter](../scripts/export_code.py) copies current working files, including
uncommitted edits, from `src/knot/`, `tests/`, `scripts/`, `queries/`, `docs/`,
`design_decisions/` and `data-examples/`. It also copies named root files,
the lockfile and the specific GitHub templates and workflow on its list.
It rejects symlinks in selected paths. Git history, personal datasets at the
checkout root, virtual environments and build outputs stay behind.

Review the exported files **before running them or sharing them**. The exporter
cannot recognise private content in an allowed directory. Repeat the export to a
new directory after changes. Existing public clones can retain their history.

## Verification before publication

Start from the reviewed export.

```sh
cd ../knot-code
uv sync --locked
uv run --locked just check
uv run --locked just run view example --no-open
```

Run the [browser checks](../CONTRIBUTING.md#viewer-and-browser-checks)
with Chromium and Firefox. Exercise the [temporary note](../README.md#try-a-note-in-a-separate-folder)
and the [garden demo](../data-examples/README.md). Confirm that edits, review
permissions and saved source pins still behave as documented.

```sh
uv run --locked just test-package
uv run --locked just build
tar -tzf dist/*.tar.gz
python3 -m zipfile -l dist/*.whl
```

Use a fresh output directory for each candidate. The package test builds in a
temporary directory and runs the full suite from the unpacked source archive.
It installs the wheel with the viewer extra in a separate environment and
exports the synthetic example. The build command leaves a source archive and
wheel in `dist/`. Check those exact files before distribution.

- Verify package and CLI metadata, licence texts, bundled assets, examples and
  dependency obligations. Repeat the [viewer audit](viewer-licences.md) if any
  embedded bytes or dependencies change.
- Check the source archive includes test fixtures and configuration. Unpack it in
  a fresh folder, run `uv sync --locked` and repeat `uv run --locked just check`.
- Review the file lists for unexpected data, credentials, paths and caches.
  Check relative documentation links and the commands shown to new users.
- Exercise dataset selection, local Git synchronisation and MCP grants with
  temporary data and local remotes. Verify that copying a dataset preserves
  source hashes, revision and assertion IDs and reviews.
- Record the tested commit, environments, artifacts and outstanding limitations
  with the release. Publishing and tagging are separate maintainer actions.

## Retired research

The 29 experiment directories and their private outputs have been removed from the
working tree. [ADR 0042](../design_decisions/0042-retire-experiments-and-export-tool-only.md)
records the outcomes, rejected alternatives and retained production changes. The
old local Git history was subsequently discarded at the owner's request. Detailed
experiment artifacts are no longer retained here. Dataset-owned curation records
and saved note revisions remain unchanged.

The supported benchmark accepts an explicit source-pinned question manifest:

```sh
just benchmark-retrieval --data-root /absolute/path/to/store \
  --questions /absolute/path/to/questions.json --output /tmp/knot-benchmark.json
```

Question manifests and reports can contain private evidence. Keep them with the
corresponding private dataset, outside the tool checkout.

## Personal-information checks

Use invented names, projects and scenarios in fixtures. Browser checks must select
synthetic records or inspect a supplied export generically, without embedding real
note IDs, quotations or private project names. Apply the same review to agent
instructions, ADRs, licence attribution, hidden files and generated caches. Preserve
third-party licence notices.

Python bytecode and tool caches can retain local paths or old fixture strings.
Use `PYTHONDONTWRITEBYTECODE=1 RUFF_NO_CACHE=true just check` during a privacy audit,
and remove stale caches afterward. Ignoring a file does not remove its contents.
Git history and repository configuration require separate inspection; sanitising
current files does not sanitise earlier commits or remote URLs.

## Historical verification

The v0.3.0 feature update lets ordinary notes keep explained links and overlapping
theme memberships through the local Library editor. Organisation-only changes
participate in revision checks, draft warnings and retries. Historical memberships
survive catalogue changes; theme definitions, entity declarations, curation and
claim review retain their existing workflows. See
[ADR 0050](../design_decisions/0050-owner-local-library-authoring.md).
The source passed 550 tests and lint/format checks. Chromium and Firefox authoring
checks cover the new controls, backlinks, conflict comparisons, unchanged saves,
lost responses across catalogue changes, unavailable theme choices and retained
memberships. The Chromium offline Library/Graph suite also passed, including
eight accelerated hours of Idle and camera/layout checks. This is not a real-time
memory soak test. Wheel and source archives include the organisation controller and
consistent v0.3.0 metadata, licences and public examples. The packaged server saved
links and themes against a synthetic dataset, refreshed its snapshot and exported
a read-only page. Existing cached build tooling was used without new dependencies.

The v0.2.0 feature update adds optional owner-local Library authoring through
`knot serve`. Ordinary Markdown/Org notes can be created, previewed and edited
through the existing note APIs, with immutable history, conflict detection and
safe retries. Curated notes and pinned sources remain read-only in this editor;
offline exports contain no editing capability. See
[ADR 0050](../design_decisions/0050-owner-local-library-authoring.md).
The source passed 543 tests and lint/format checks. Chromium and Firefox authoring
checks cover actual saves, concurrent edits, retained drafts, lost responses,
refresh failures, delayed previews, Unicode, CRLF and Org. The Chromium offline
Library/Graph regression also passes, including eight accelerated hours of Idle
and continuous camera/layout checks. Accelerated playback does not establish
real-time memory behaviour, and drafts remain in memory only.
The v0.2.0 wheel and source archive were checked for editor assets, MIT metadata,
third-party notices, public examples and excluded runtime/private data. The wheel's
local server saved a synthetic revision, refreshed its snapshot and produced a
read-only export using the existing dependencies; no new dependencies were installed.

The v0.1.1 maintenance update separates terminal workflows, navigation and graph
styling, and makes audit/retrieval stages explicit. Unsupported CLI dataset-prefix
combinations now produce an argument error rather than reaching an unrelated
handler. Existing knowledge formats, provenance and access policies are unchanged;
see [ADR 0049](../design_decisions/0049-explicit-workflow-and-presentation-boundaries.md).
The refactored source passed 531 tests, lint/format checks and the Graph/Library
browser suites in Chromium and Firefox, including eight accelerated hours of Idle
playback. Frozen retrieval responses and six complete synthetic audit reports
match their pre-refactor results. Accelerated playback is not a real-time memory
soak test. The v0.1.1 wheel and source archive include the new modules and only
declared public examples; package metadata, the packaged CLI and the MCP version
were checked without installing new dependencies.

The v0.1.0 code export passed 528 tests, lint and formatting, 337 local documentation
links, Graph/Library checks in Chromium and Firefox, and legacy viewer browser
checks. Wheel and source archives excluded private data and runtime artifacts;
both installed exporters rendered synthetic examples with complete software
notices. Repeat the relevant checks when release files change.
