# ADR 0061: Follow a record and its evidence on one continuous map

- Status: Accepted
- Date: 2026-12-20
- Implementation: Implemented in the Graph/Library viewer
- Related: [0026](0026-live-offline-graph-filters.md), [0050](0050-owner-local-library-authoring.md)
- Supersedes: [0047](0047-unified-knowledge-library-and-graph-exploration.md) only for the primary graph layout and the transition to overview
- Superseded in part by [0062](0062-whole-graph-zoom.md) for the unselected landing view, grouped counts and drawing limits.

## Context

Following an idea through several records involved switching between a radial
neighbourhood and a separate map. Zooming in one layout exposed more labels,
while zooming in the other exposed records. A fast wheel gesture could replace
the names under the pointer. The map also drew one stroke for several claims
between a pair of records, making their individual directions and review states
hard to discover.

## Decision

Use the existing map for record selection and overview. A selection keeps a
visible record in place. Overview fits the same geography. Store the camera,
visible label offsets, selected relationship and recent steps in the viewer's
existing in-memory navigation history. Keep the original landing behaviour,
explicit fragment routes and access to the same record in Library.

Use actual label dimensions to make room locally. Give existing names and the
pointer target priority. Wheel and pinch input change the camera continuously.
Space for additional names opens in small increments with separate thresholds
when reversing direction. Show counts for grouped records. Proximity has no
evidence meaning. Draw claims and saved navigation with distinct strokes and
horizontal verbs. Parallel assertions retain individual paths, inspection
targets, review status, origin, qualifications and pins. Keep the complete
paged text alternatives available independently of the drawing budget.

## Alternatives

- Retain separate Focused and Whole map screens with a simpler switch.
  This preserves manual placement but still changes geography when exploring
  a connection from the overview.
- Use a continuously moving full network as the primary layout. It shows
  every eligible record but increases motion, collision and processing costs
  as the snapshot grows.

Keep both manual branches and full-network motion as optional layouts.

## Consequences

The first map visit builds the display hierarchy. Dense views measure a
bounded set of candidate names and count remaining records by screen area.
Names or verbs without enough space remain available through search and the
connection lists. The map draws at most 40 labelled records and 300 links.
The selected record can remain visible outside a display filter. Filtering
does not limit the contents of an export.

The offline file and optional local editor share the same presentation assets.
This decision changes no record, claim, retrieval, review or permission rules.
Idle retains its renderer, controls and playback defaults.

## Validation and implementation

The [viewer guide](../docs/viewer.md#follow-a-connection-on-the-graph) describes
the controls. [Layout tests](../scripts/test_library_map.cjs) cover grouping,
reversal thresholds, collision checks and bounded measurement. The
[browser harness](../scripts/test_library_browser.cjs) exercises reading,
exact sources, navigation and the older layouts. Its [map checks](../scripts/test_continuous_graph.cjs)
cover separate claims citing one passage, keyboard focus, pointer zoom,
touch emulation in Chromium, history and return from Idle at two widths.
