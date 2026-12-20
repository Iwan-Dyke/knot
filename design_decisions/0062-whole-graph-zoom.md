# ADR 0062: Show the whole graph and reveal detail on zoom

- Status: Accepted
- Date: 2026-12-20
- Implementation: Implemented in Graph/Library
- Related: [0026](0026-live-offline-graph-filters.md), [0048](0048-idle-mode-autonomous-knowledge-exploration.md), [0050](0050-owner-local-library-authoring.md)
- Supersedes: [0047](0047-unified-knowledge-library-and-graph-exploration.md) for the initial Graph view and [0061](0061-continuous-graph-exploration.md) for the landing view, grouping and drawing limits

## Context

On an ordinary snapshot the first screen required a selection or a layout
choice before showing the network. Group counts hid individual records even
on small maps. Moving a mark to make room for its name could also move the
wheel target. The desired view shows every record from the start and lets the
reader explore the same geography at different scales.

## Decision

Fit the whole graph on entry. Give every record one stable position derived
from the existing link-based layout. Keep those positions across display
filters. Fit names around points, favouring the selection, the pointer and
existing names. Use one projection for drawing, hit testing, pan and zoom.
A name or its point follows the same record without resetting the camera.

Run the initial layout and spatial indexing in a short-lived Web Worker.
The offline HTML builds a blob from embedded application code. Post record
identifiers, titles, roles and connection endpoints with a navigation flag
as data. Keep note text, evidence and authoring functions on the page.
Only the latest pending view can mount the result. Reuse the layout until
the snapshot changes.

WebGL draws points and lines from reusable buffers. On dense maps cache
a faint background from all eligible connections. Overlapping strokes
saturate gradually. Fade this background on approach and draw local
connections individually. Keep directed arrows on Canvas 2D and names and
verbs in accessible HTML. Every relationship retains its own evidence,
qualification, review state and place in the paged text lists.

## Alternatives

- Show only a small named neighbourhood with counts for grouped records.
  This keeps rendering inexpensive but gives readers no way to point at a
  particular unnamed record.
- Draw all connections independently on every frame. With 65,000 synthetic
  connections, overlapping lines obscured neighbourhoods and consumed most
  of the rendering time on software WebGL.

## Consequences

Opening Graph incurs a layout cost. Search, Library and text connections
are available while it runs. Direct Library links skip layout. A blocked
worker falls back to synchronous computation. Missing WebGL or context loss
uses Canvas 2D with the same positions and controls. A large snapshot can
be slower on these paths.

The drawing shows up to 40 names and 300 individually routed arrows at a
time. Crowded points may overlap until the reader zooms in. Distances and
background density have no evidentiary meaning. The existing filter rules,
manual layouts, Idle renderer and playback defaults remain in place.
Display filters provide no access control.

## Validation and implementation

See the [viewer guide](../docs/viewer.md#follow-a-connection-on-the-graph)
and [synthetic measurements](../docs/library-performance.md). The
[model checks](../scripts/test_library_map.cjs) cover fixed positions,
picking and bounded label measurements. The [browser checks](../scripts/test_graph_overview.cjs)
cover worker completion after navigation, rendering every point, following
an unnamed mark, filtering, context loss and offline fallback. The
[continuous map checks](../scripts/test_continuous_graph.cjs) exercise wheel
and touch input, history, individual claims and return from Idle.
