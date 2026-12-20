# ADR 0063: Run Live network physics in a worker and draw moving records with WebGL

- Status: Accepted
- Date: 2026-12-20
- Implementation: Implemented in Graph/Library
- Related: [0062](0062-whole-graph-zoom.md), [0048](0048-idle-mode-autonomous-knowledge-exploration.md), [0050](0050-owner-local-library-authoring.md)
- Supersedes: [0047](0047-unified-knowledge-library-and-graph-exploration.md) only for the renderer and forces in the optional Live network layout

## Context

Live network began on a square grid. Layout and drawing competed with
pointer input on the main thread. With 15,000 synthetic records and 65,000
connections, individual frames could take seconds. Readers want the
neighbours of a dragged record to respond while zoom continuously reveals
names and relationships. The default map must retain its stable geography.

## Decision

Start from a copy of the continuous map's positions. Simulate the eligible
graph in a dedicated worker built from embedded code. Send numeric
coordinates, endpoint indices, spacing and drag input. Keep record contents,
inspection and authoring on the page. Allow one outstanding step request and
reuse the transferred position buffer. A fixed time step and bounded catch-up
keep motion independent of camera input.

Average spring forces at each endpoint, cap the influence of long links,
and separate neighbours using a bounded spatial grid. Damping and cooling
let the worker stop. When a drag wakes a settled layout, subtract the
residual forces at rest so distant groups stay still. Rebuild springs when
the visible graph changes. Stop the worker on pause, navigation away, tab
hiding or entry into Idle.

Reuse the map's WebGL surface, pointer input, HTML controls, individual
arrows and evidence inspector. In Live network, stream all eligible marks
and a bounded set of lines from current positions. The fixed map's density
image and spatial index would point at old positions. Choose names from the
current viewport and give connected endpoints priority as space opens.

## Alternatives

- Retain vis-network for the full layout and reduce label density. That
  still leaves simulation and per-edge drawing on the main thread.
- Apply physics only to records inside the camera. Crossing a viewport
  boundary would change the forces and disrupt the area being explored.

## Consequences

The default map, Branch layout, Idle and legacy viewer retain their roles.
Live network keeps separate positions in page history. Large graphs cost
more memory, and nearby marks can overlap until zoomed. Background lines
are sampled on dense networks. The text lists retain individual connections
and evidence. Proximity conveys no review decision. Filters change display
and simulation membership only.

Browsers without WebGL use Canvas 2D. A blocked worker runs the same forces
on the page, which may reduce responsiveness on large snapshots.

## Validation and implementation

See the [viewer guide](../docs/viewer.md#optional-layouts) and
[synthetic measurements](../docs/library-performance.md). The
[force checks](../scripts/test_library_forces.cjs) cover convergence,
collisions, hubs and drag responses. The [offline browser checks](../scripts/test_live_network.cjs)
exercise actual worker traffic and drawing, navigation, evidence, reduced
motion and fallbacks. The [local authoring checks](../scripts/test_library_authoring.cjs)
exercise index rebuilding after snapshot growth.
