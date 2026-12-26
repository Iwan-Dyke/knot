# Contributing to KNOT

You can contribute with a small reproduction, a documentation correction, a test
or a code change. Start with the task you want to make easier. For a large change,
describe the proposed behaviour and tradeoffs in an issue before investing in it.
Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## Work with invented data

Use [the garden example](data-examples/README.md) or create a temporary dataset.
The tests and demo need no personal dataset or account. Keep real notes, source
quotations, access grants, secrets, session URLs, exports and identifying paths out
of issues, patches, logs and screenshots. Filters change what a viewer displays.
The HTML still contains the exported content.

Report possible vulnerabilities [in private](SECURITY.md). For ordinary problems,
[open an issue](https://github.com/Iwan-Dyke/knot/issues/new/choose) with a small
example, expected and observed behaviour, the commit or version and your environment.

## Set up a checkout

On Linux or WSL, install Git, Python 3.12+ and [uv](https://docs.astral.sh/uv/).
For all integration checks, install Node.js and Pandoc. Run from the repository root.

```sh
uv sync --locked
uv run --locked just run view example --no-open
uv run --locked just check
```

The default development group includes just, Ruff, pytest, pytest-asyncio,
pre-commit, the viewer and the MCP SDK. Activate it with `source .venv/bin/activate`
to use the shorter `just` and `knot` commands in the guides. You can also prefix
them with `uv run --locked`. The suite uses local files and temporary services.
It needs no container, credentials or external database.

## Make a change

1. Find the owning module in [the architecture guide](docs/architecture.md).
   Read its tests, relevant [guides](docs/README.md) and [decisions](design_decisions/README.md).
2. Reproduce the behaviour with a failing test where practical. Use the smallest
   change that meets the requirement and preserves existing callers.
3. Run the focused tests, then `just check`. Update the affected guide and provide
   steps for another person to verify the change.

| Command | Purpose |
| --- | --- |
| `uv run --locked just run --help` | Run the checkout CLI |
| `uv run --locked just test tests/test_notes.py -q` | Pass a path or options to pytest |
| `uv run --locked just test -m 'not integration'` | Run fast unit checks |
| `uv run --locked just test -m integration` | Check interactions across components, processes and local services |
| `uv run --locked just lint` | Check Python with Ruff |
| `uv run --locked just format` | Apply the formatter to Python files |
| `uv run --locked just check` | Lint, check formatting and run the full pytest suite |
| `uv run --locked just build` | Build a source archive and wheel in `dist/` |
| `uv run --locked just test-package` | Run the suite from the source archive and export a demo from the installed wheel |

### Optional Git hooks

```sh
uv run --locked pre-commit install
uv run --locked pre-commit run --all-files
```

The hooks check the lockfile when its inputs change and run Ruff on staged Python
files. They leave files untouched. Install them only in a checkout where you want
them. CI runs the full checks independently.

### Code and tests

- Keep Python under `src/knot/` with the feature it serves. Use canonical imports
  for new code and preserve the existing compatibility imports. Prefer functions
  and small modules until a separate abstraction has a clear job.
- For new production Python, use `from __future__ import annotations`, type hints,
  `pathlib.Path` for paths and f-strings for interpolation. Use dataclasses for small
  structured values where helpful. Ruff formats to 100 columns with single quotes.
- Catch specific errors where you can recover or explain how to proceed. Preserve
  the cause when translating an exception. Keep errors free of private content.
- Add pytest cases to `tests/test_<module>.py` and group related behaviour in
  `Test<Behaviour>` classes. Use plain assertions, `pytest.raises` and
  `@pytest.mark.asyncio` for async tests. When checking a broad exception such as
  `ValueError`, match the part of the message that identifies the failure.
- Keep shared synthetic data builders in `tests/support/` and give reusable helpers
  typed signatures. Use fixtures to give each test fresh state.
- Prefer fast unit tests. Mark tests that cross component, process or service
  boundaries with `@pytest.mark.integration`. Use browser tests for critical user journeys.
- Pytest sets temporary `KNOT_CONFIG`, `KNOT_DATA_ROOT` and `XDG_CACHE_HOME` before
  collection. Give each test its own `tmp_path` when writing state. Use local Git
  remotes. Never use an owner's dataset to reproduce a problem.

Keep authoritative source bytes intact. Make knowledge changes through the note,
curation and review APIs. A navigation link, a saved claim and a review have
different meanings. [AGENTS.md](AGENTS.md) covers agent-specific workflows.

### Viewer and browser checks

Use Node 24 and the locked development tools for viewer changes. The HTML
exporter embeds plain JavaScript directly. Reading a snapshot requires only
a browser. Install browser system libraries if your OS needs them.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run check
node_modules/.bin/playwright install chromium firefox
uv run --locked just test-browser chromium
uv run --locked just test-browser firefox
```

`npm run check` runs Prettier, checks JSDoc with TypeScript without emitting
files, then runs the Node unit tests. Use `npm run format` for formatting.
Keep shared types in `scripts/types/`, next to the tests and outside the
shipped JavaScript. Give pure behaviours named `node:test` cases. They must
also work with Node alone during `just check`. Keep browser journeys in
small functions with shared Playwright setup in `scripts/browser/` and
synthetic data builders in `tests/support/`.

Both browser commands exercise offline reading, graph navigation, Idle, local editing
and opt-in review with synthetic data. Chromium also covers the legacy viewer. The scripts print
their artifact directories. Use `just test-library-authoring firefox` or
`just test-idle chromium` for a focused run. See [Library performance](docs/library-performance.md)
for measurement conditions and limits. To check just the review journeys, run
`node scripts/test_library_browser.cjs chromium --review-only` for offline use
and `node scripts/test_library_authoring.cjs chromium --review-only` for owner decisions.

### Dependencies and design decisions

Declare compatible releases with `~=` in `pyproject.toml`. Update `uv.lock` with
`uv lock` and review the resulting diff. Keep PyVis at the exact version covered
by the [viewer asset audit](docs/viewer-licences.md). Document new dependencies
and their licences in [the notices](THIRD_PARTY_NOTICES.txt).

Put task guides in `docs/` and API details in `docs/reference/`. For a significant
design decision, use the [ADR template](design_decisions/TEMPLATE.md) to explain
why, alternatives and consequences. Put any Mermaid flow in a neighbouring
`*-flow.md` file and link it. Keep acceptance separate from implementation status.

## Submit for review

Keep each pull request focused. Use a short commit subject of five to nine words
explaining why the change matters, such as `Keep contributor tests away from personal notes`.
Omit ticket prefixes and generic `fix` or `bug` labels. Never force-push to `main`.

Explain the problem, result, checks you ran and remaining limitations. Distinguish
existing failures from regressions and flag changes to data formats, evidence,
access or dependencies. The [release guide](docs/release.md) covers checks in a
fresh code export and distribution review.

Contribute only material you have the right to distribute under [MIT](LICENSE).
Retain attribution and third-party notices. The [licence scope](LICENSE_SCOPE.txt)
excludes personal datasets and private research.
