# ADR 0066 — Choose which names appear first on the map

- **Status** Proposed
- **Date** 2026-12-21
- **Implementation** Implemented in the continuous map and Live network
- **Related** [0050](0050-owner-local-library-authoring.md), [0062](0062-whole-graph-zoom.md), [0065](0065-live-network-groups.md)
- **Supersedes** None

## Context

A crowded map can show far more points than names. A useful starting note
may have few links. A record connecting two groups can also be hard to spot
among the many neighbours of a hub. Readers need a way to find those names
without losing their bearings or confusing prominence with evidence.

## Decision

Give readers three levels of label priority. Landmark takes priority from
Overview, Important after zooming in and Normal uses ordinary placement.
The current selection, zoom target and pointer or keyboard target come first.
Keep the existing label budget, collision checks, positions and forces.

An optional worker uses the Live network grouping on the eligible graph.
It recommends one well-connected hub per qualifying group and highlights
records linking groups at the next zoom level. Each distinct neighbour counts
once. A stable map order breaks ties. Reuse suggestions while panning, zooming
or changing layout. Recompute after a filter or data change.

Save the switch and explicit record choices with the dataset, keyed by logical
ID. Default removes a choice. A saved level always wins over a suggestion.
Use the authenticated local session for changes and check the previous value
of each choice on save. Export only settings for records in the snapshot.
Offline users can try the switch temporarily.

## Alternatives

- Global degree alone favours large groups and misses lightly linked records.
- Changing node mass or spring strength would move a familiar map when the
  reader changes a preference.
- Saving computed weights would leave stale suggestions when filters change
  and introduce frequent changes to the dataset.

## Consequences

Guides add an optional grouping pass and a temporary adjacency index. The
worker has an offline main-thread fallback. A cross-group link is a navigation
hint. It establishes neither a unique path nor the strength of a claim.
Labels can still be omitted for lack of space. Data owners should treat the
exported choices as disclosed alongside the records.

## Validation and implementation

The [viewer guide](../docs/viewer.md#choose-which-names-appear-first) describes
the controls and the [dataset guide](../docs/datasets.md#map-priorities)
defines the file. Synthetic tests cover grouping, label competition, owner
conflicts, snapshot refresh, keyboard previews and unchanged settled positions.
