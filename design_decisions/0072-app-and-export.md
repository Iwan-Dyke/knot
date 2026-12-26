# ADR 0072: Separate opening KNOT from exporting a file

- Status: Proposed
- Date: 2026-12-26
- Implementation: Implemented in the checkout
- Supersedes the launch defaults in [0047](0047-unified-knowledge-library-and-graph-exploration.md)
  and command names for offline exports in [0050](0050-owner-local-library-authoring.md).

## Context

The offline reader predated the local editor. Both launched a browser with
the same navigation. A note saved from the CLI suggested opening the static
copy, even if the app was already running. This made it easy to end up in a
second tab with older data and no editing controls.

## Decision

Give the local app one launcher, `knot serve`. Use that server for the example
with temporary data. After a CLI save, suggest refreshing the running app
first. Keep `knot export` as a file operation. The standard export and the
session use the same verified projection, HTML template and navigation.
Every local session supports note editing and [review decisions](0071-viewer-review.md).
The exported file has no session credentials or write access to the dataset.

## Alternatives

Redirecting old commands to the server would turn a read-only script into
a long-running editor. Keeping aliases for export would silently save a file
when someone intended to open the app. Removing exports would break offline
reading and the specialised graph filters.

## Consequences

Remove the previous CLI names, private recipe shortcuts and browser flags on
exports. An outdated command stops before opening a session or writing a file.
Only `knot serve` supports `--no-open` for printing a session URL.
The header identifies the session or export. The change leaves note history,
dataset selection, access grants and the text client API intact.

## Validation and implementation

The [command tests](../tests/test_export_cli.py) check browser launch, rejection
of retired commands, cache reuse and dataset selection. The
[browser journeys](../scripts/test_library_authoring.cjs)
exercise the same app on temporary data, verify that demo edits stay isolated
and check that exports carry no editing capability.
See the [migration guide](../docs/viewer.md#moving-from-earlier-commands).
