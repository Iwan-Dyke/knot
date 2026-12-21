# ADR 0065 — Give connected groups room in Live network

- **Status** Proposed
- **Date** 2026-12-21
- **Implementation** Implemented in the optional Live network layout
- **Related** [0062](0062-whole-graph-zoom.md), [0063](0063-live-network-physics.md)
- **Supersedes** None

## Context

Springs and local repulsion can leave several groups interleaved when a few
links join their hubs. Simply increasing the spacing also stretches the
bridges and can push records beyond the overview. A wide graph stage and a
narrow one have different amounts of room along each axis. Readers need to
keep their bearings when they zoom, pause or return from an inspection.

## Decision

Keep the continuous map fixed. In Live network, use its coordinates as a
repeatable starting reference. The existing offline worker derives temporary
groups from the eligible endpoints. Each distinct neighbour gets one vote.
A bounded number of passes identifies local hubs. Split a connected component
only when it contains multiple groups with strong internal connections.
Attach fringe records to a nearest group and leave isolates free.

Divide the available area according to group size and the shape of the stage.
Order neighbouring groups together where possible, then reflect subdivisions
when doing so shortens the bridges between them. These regions guide motion
gently. A record can cross a boundary, and every eligible edge still exerts a
spring force. As motion cools, increase the separation of individual marks.

The page retains the last painted positions and opening step. A restarted
worker uses the original map reference to avoid swapping groups halfway
through the animation. Zoom changes the camera and the visible detail.
It does not rebuild the arrangement.

## Alternatives

- Group only by connected component. A single bridge would merge two otherwise
  distinct neighbourhoods.
- Put each group in a fixed box. Rigid bounds would interfere with dragging,
  and a box could suggest a classification the data never asserted.

## Consequences

The worker builds a temporary adjacency index and spends extra time on layout
at startup. The result is a heuristic. Dense regions can overlap and bridges
can cross. Proximity conveys no review status, evidence or access rights.
No group is written into the snapshot or source data. The default map, Branch
and Idle keep their own layouts.

## Validation and implementation

The [force checks](../scripts/test_library_forces.cjs) start four groups
interleaved, exercise sparse and repeated links, and interrupt the opening
animation. The [browser checks](../scripts/test_live_network.cjs) exercise a
[synthetic network](../tests/support/live_network.py) at two viewport sizes,
including a return to the zoomed continuous map and back to the settled pose.
See [measurements and limitations](../docs/library-performance.md).
