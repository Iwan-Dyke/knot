# ADR 0064 — Check contributions without a personal dataset

- **Status** Proposed
- **Date** 2026-12-20
- **Implementation** Local commands and CI configuration implemented
- **Related** [0038](0038-open-source-tool-and-private-datasets.md), [0042](0042-retire-experiments-and-export-tool-only.md)
- **Supersedes** None

## Context

A contributor needs to reproduce a result from a clean checkout. Previously the
test recipe isolated dataset selection, but running the test runner directly
bypassed that protection. The development extra left the test runner and command
runner up to the contributor. Testing only from a checkout also allowed a source
distribution to omit test helpers without anyone noticing.

## Decision

Use one [contributor workflow](../CONTRIBUTING.md) locally and in CI. Keep
compatible Python requirements in `pyproject.toml` and check in a reviewed
`uv.lock` for the checkout. The [audited viewer](../docs/viewer-licences.md)
requires an exact PyVis release because the exporter embeds specific files.

Have pytest set temporary paths before collection. It can run existing unittest
cases alongside new pytest cases. Start browser checks with explicit temporary
settings and public examples. Run Ruff and tests from the same just recipes on
Linux. Keep Git hooks optional. [The check flow](0064-reproducible-contributor-checks-flow.md)
shows which steps need a browser or a separate environment.

## Alternatives

Pinning every dependency in the published package would unnecessarily constrain
applications installing KNOT alongside other tools. Resolving every dependency
from scratch on each test run could obscure the cause of a failure. Containers
would add setup cost for local tests that only need files, local Git and loopback.

## Consequences

Contributors must review lockfile changes and keep the CI matrix and browser
version current. Python dependencies in a checkout are locked. System tools and
compatible dependencies resolved by an independent wheel install can vary.
Tests must still choose temporary paths when they override configuration.
A clean run cannot certify that an example or release artifact is safe to share.

## Validation and implementation

[Command tests](../tests/test_install.py) exercise both test entry points and
preserve simulated owner settings. [Export tests](../tests/test_export_code.py)
check the contributor files and reject linked paths. Follow the
[release checks](../docs/release.md#verification-before-publication) in a fresh
export and inspect both archives. Verify the hosted workflow on a GitHub run.
