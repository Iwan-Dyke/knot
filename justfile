export PATH := justfile_directory() + "/.venv/bin:" + env_var("PATH")
set positional-arguments

# Run the suite or pass a test path and pytest options.
test *args:
    PYTHONPATH=src .venv/bin/python -m pytest "$@"

# Run the checkout CLI, showing help by default.
run *args:
    ./knot "$@"

# Build the source distribution and its wheel without publishing.
build destination="dist":
    uv build --no-sources --out-dir "$1"

# Test the source archive and the installed wheel outside the checkout.
test-package:
    #!/usr/bin/env bash
    set -euo pipefail
    work="$(mktemp -d)"
    trap 'rm -rf -- "$work"' EXIT
    just build "$work/dist"
    uv venv --python .venv/bin/python "$work/venv"
    cd "$work"
    unset PYTHONPATH VIRTUAL_ENV UV_PROJECT_ENVIRONMENT
    export KNOT_CONFIG="$PWD/config.json" KNOT_DATA_ROOT="$PWD/data"
    mkdir source
    tar -xzf dist/*.tar.gz -C source --strip-components=1
    (cd source && uv run --locked just test -q)
    wheel=(dist/*.whl)
    uv pip install --python venv/bin/python "${wheel[0]}[visualisation]"
    XDG_CACHE_HOME="$PWD/cache" venv/bin/knot export example --output example.html
    test -s example.html

inventory:
    PYTHONPATH=src .venv/bin/python -m knot.ingestion.inventory

lint:
    ruff check --no-cache src tests scripts

format:
    ruff format src tests scripts

format-check:
    ruff format --check src tests scripts

check: lint format-check test

# Offline Graph/Library and owner editing. The legacy harness uses Chromium.
test-browser browser="chromium":
    #!/usr/bin/env bash
    set -euo pipefail
    work="$(mktemp -d)"
    trap 'rm -rf -- "$work"' EXIT
    export KNOT_CONFIG="$work/config.json" KNOT_DATA_ROOT="$work/data"
    node scripts/test_library_browser.cjs "$1"
    node scripts/test_library_authoring.cjs "$1"
    if [[ "$1" == chromium ]]; then node scripts/test_viewer_browser.cjs; fi

# Requires the optional Playwright installation used by the viewer browser tests.
test-idle browser="chromium":
    node scripts/test_library_browser.cjs {{quote(browser)}} --idle-only

# Requires the optional Playwright installation; uses temporary synthetic data.
test-library-authoring browser="chromium":
    node scripts/test_library_authoring.cjs {{quote(browser)}}

migrate:
    PYTHONPATH=src .venv/bin/python -m knot.ingestion.migrate
    PYTHONPATH=src .venv/bin/python -m knot.graph.knowledge build

organise:
    PYTHONPATH=src .venv/bin/python -m knot.graph.knowledge build

knowledge *args:
    PYTHONPATH=src .venv/bin/python -m knot.graph.knowledge "$@"

themes:
    PYTHONPATH=src .venv/bin/python -m knot.graph.knowledge summary

query file="queries/evidence.rq":
    PYTHONPATH=src .venv/bin/python -m knot.graph.query {{quote(file)}}

retrieval +args:
    PYTHONPATH=src .venv/bin/python -m knot.retrieval_engine.service "$@"

evaluate +args:
    PYTHONPATH=src .venv/bin/python -m knot.evaluation.cli "$@"

explain +args:
    PYTHONPATH=src .venv/bin/python -m knot.interfaces.explanation_cli "$@"

answer +args:
    PYTHONPATH=src .venv/bin/python -m knot.interfaces.answer_cli "$@"

notes *args:
    PYTHONPATH=src .venv/bin/python -m knot.interfaces.note_cli "$@"

quality *args:
    PYTHONPATH=src .venv/bin/python -m knot.diagnostics.quality "$@"

curate +args:
    PYTHONPATH=src .venv/bin/python -m knot.curating.candidates "$@"

benchmark-retrieval *args:
    PYTHONPATH=src .venv/bin/python -m knot.diagnostics.benchmark "$@"

benchmark-coverage *args:
    PYTHONPATH=src .venv/bin/python -m knot.diagnostics.coverage_benchmark "$@"

diagnose-curation *args:
    PYTHONPATH=src .venv/bin/python -m knot.diagnostics.curation "$@"

mcp *args:
    PYTHONPATH=src .venv/bin/python -m knot.interfaces.mcp_server "$@"

review +args:
    PYTHONPATH=src .venv/bin/python -m knot.reviewing.writer "$@"

# Start the local app. Use "just serve example" for a disposable demo.
serve *args:
    ./knot serve "$@"

# Save a read-only HTML file without launching a browser.
export *args:
    ./knot export "$@"

[private]
visualise *args:
    ./knot view "$@"

[private]
browse *args:
    ./knot browse "$@"

example-data destination:
    PYTHONPATH=src .venv/bin/python scripts/example_data.py {{quote(destination)}}

[private]
visualise-theme theme focus="":
    ./knot export --legacy --theme {{quote(theme)}} --focus {{quote(focus)}}

[private]
visualise-frameworks focus="":
    ./knot export --legacy --frameworks --focus {{quote(focus)}}

export-code destination:
    .venv/bin/python scripts/export_code.py {{quote(destination)}}

dataset +args:
    PYTHONPATH=src .venv/bin/python -m knot.interfaces.dataset_cli "$@"
