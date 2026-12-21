# ADR 0068 — Follow a neighbourhood without losing the map

- **Status** Proposed
- **Date** 2026-12-21
- **Implementation** Implemented in Graph
- **Related** [0061](0061-continuous-graph-exploration.md), [0062](0062-whole-graph-zoom.md), [0063](0063-live-network-physics.md), [0066](0066-map-label-priorities.md)
- **Supersedes** None

## Context

In the public example, selecting Rainwater trial left unrelated verbs as
prominent as the relationships under investigation. In a dense group,
hiding unrelated records alone can leave hundreds of neighbours crowded
into a small part of the screen.

## Decision

Selecting a record on either map gives its direct neighbours first choice
of label space and fades the rest of the map. Keep the camera still until
the reader isolates the neighbourhood. At that point fit its existing
positions and remember the previous camera. The record count in the
legend offers a choice of distance only while there is a selection.

Measure the shortest distance from any selected record along the current
filtered links. Walk both directions for discovery. Render each arrow in
its saved direction with its own evidence. Use the same nearby records for
drawing, choosing labels and hit testing. Leave the layout, simulation,
connection list and access rules independent of that visual choice.

## Alternatives

A permanent set of radius and visibility controls would compete with zoom
and filters even before the first selection. Recomputing the layout from
the smaller graph would move familiar landmarks and change live forces.
Zooming on every selection would interrupt readers following adjacent
records at a scale they already chose.

## Consequences

The reader can follow a path, compare overlapping neighbourhoods and
return to the previous view. A second activation needs a discoverable
equivalent in the legend. Very dense groups still need zoom or the text
list to read every relationship. The extra selections and camera stay in
the existing browser history session. Shared record links continue to
identify a single record.

## Validation and implementation

The [viewer guide](../docs/viewer.md#explore-a-neighbourhood) describes
the interaction. [Map tests](../scripts/test_library_map.cjs) check
distance and framing. [Browser journeys](../scripts/browser/graph_focus.cjs)
cover selection, evidence, history and Live network. The [overview
checks](../scripts/test_graph_overview.cjs) exercise drawing and picking
with synthetic data.
