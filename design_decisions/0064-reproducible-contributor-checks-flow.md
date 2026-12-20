# Contributor checks

[ADR 0064](0064-reproducible-contributor-checks.md) explains the choice of tools.
A clean checkout supplies all examples used by these checks.

```mermaid
flowchart TD
    Source["Checkout and uv.lock"] --> Sync["uv sync --locked"]
    Sync --> Hooks["Optional local pre-commit checks"]
    Sync --> Check["just check on Python 3.12, 3.13 and 3.14"]
    Check --> Ruff["Lint and format check"]
    Ruff --> Tests["pytest with temporary settings"]
    Tests -->|CI on Python 3.12| Package["Build source archive and wheel"]
    Package --> Archive["Run pytest from unpacked source archive"]
    Archive --> Demo["Install wheel outside checkout and export demo"]
    Demo --> Browser["Run checkout browser tests with synthetic data"]
    Browser --> Chromium["Chromium, including legacy viewer"]
    Browser --> Firefox["Firefox"]
```

A maintainer reviews the actual archives, documentation and notices separately
before distribution. None of the checks publishes a package or selects a personal
dataset.
