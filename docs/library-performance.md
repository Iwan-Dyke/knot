# Library performance validation

The local app and offline file share a viewer. Lazy DOM rendering and bounded
graph layout reduce interactive work, but the full embedded payload still loads.
The measurements below use synthetic data. Owner read timings and browser
rendering timings measure different stages.

## Verified snapshot construction

The Library replays reviews once. It retains the original endpoints when
history or identity bindings require them. One walk of each note chain supplies
the native projection and revision metadata. The owner view can reuse verified
heads only within this build, after matching the committed registry and exact
manifest hash. A scoped request cannot use that shortcut. Current notes and
source records share a verified reader for that store and call. Uncited older
bodies stay out of the snapshot. A subsequent build verifies the inputs again.

The local change signature includes the relative paths and SHA-256 digests
of regular files under the managed dataset directories, except lock files.
Directory-relative opens reject symlinks, including dangling links, while
keeping the same path order. Generated views and modification times do not
participate. Callers must check `fingerprint_covers_sources` before using
the signature to skip a build. Imported evidence may live elsewhere.

External owner clients use [`knot.text/1`](reference/python-api.md#owner-local-text-clients)
for verified text snapshots. The viewer also generates markup. Run
`just test tests/test_library_snapshot.py` to check the signature, history,
body verification and rendering behavior.

## Measuring owner reads

Run this command from the checkout with the locked development environment.

```sh
PYTHONPATH=src .venv/bin/python scripts/benchmark_reliability.py --sizes 10 100 500 1200 --repetitions 7
```

Each size is the count of synthetic source-backed claims. The harness
creates half as many native notes with roughly 2 KiB of text, revises every
fourth note and records up to ten reviews. It asserts active and historical
counts, uses temporary directories and opens only an ephemeral loopback
viewer. Fixture creation falls outside the measurements.

Each JSON line reports median elapsed milliseconds for graph preparation,
end-to-end unranked retrieval, a full content signature, text snapshot
construction and warm viewer access. The retrieval time includes preparation.
Warm access includes fingerprint validation. `writer_wait_ms` measures how
long a writer waits for the server lock while the handler sends a snapshot
to a transport stalled for 150 ms. It excludes the decision and disk write.
Snapshot and offline HTML sizes are uncompressed bytes. Vary trial order,
use the same Python and harness on both versions, and record filesystem and
CPU conditions when comparing results.

The viewer serialises expensive reads independently of mutations. It releases
the writer lock before response serialisation and transport. A slow SELECT
or rebuild that observes a concurrent change returns a conflict. In-flight
responses can still finish against an intact earlier snapshot. See
[the concurrency tests](../tests/test_library_server.py).

## Approving a relationship in Review

The first approval in an owner session reads and replays the review chain
under the review lock. Consecutive approvals can reuse that graph and the
native source metadata in memory. Each approval reads the cited files again,
checks the quotation and locator, and rechecks the dataset fingerprint under
the lock before writing. The session keeps no cache on disk.

After the write the server checks the exact new event file and compares the
other file hashes with the previous snapshot. Only a match allows the browser
to update the claim, graph edge and history from the receipt. The next item
still waits for a successful save. A different decision, a changed dataset
or a failed write discards the reusable graph.

Run `node scripts/test_library_authoring.cjs chromium --review-only` to check
that two consecutive approvals keep the search and advance the selection
without downloading another snapshot. The same test covers a lost receipt
and a failed refresh. Timing depends on the size of the managed files and
the local filesystem.

## Reproduce

Install the [locked viewer tools and browsers](../CONTRIBUTING.md#viewer-and-browser-checks)
and run the checks with synthetic fixtures.

```sh
just check
npm run check
node scripts/test_library_browser.cjs chromium
node scripts/test_library_browser.cjs firefox
node scripts/benchmark_library.cjs chromium
node scripts/benchmark_library.cjs firefox
```

Set `NODE_PATH` and `PLAYWRIGHT_BROWSERS_PATH` to that installation when necessary;
Linux systems also need the browser's system libraries. No npm dependency or browser
runtime is included in KNOT's application package. The scripts report temporary
artifact directories containing HTML, screenshots or raw JSON measurements.
The Library benchmark blocks HTTP(S) requests in every cold and warm context,
records attempted URLs in `blocked_requests` and fails if any are observed.

The legacy PyVis benchmark requires an explicit exported HTML input:

```sh
node scripts/benchmark_viewer.cjs /path/to/legacy-graph.html
# Optionally choose a local artifact directory and repetition count.
node scripts/benchmark_viewer.cjs /path/to/legacy-graph.html /tmp/knot-legacy-benchmark 3
```

Its default output is a new private temporary directory, printed before measurement.
It does not select a dataset or assume a `data/` folder in the checkout. Benchmark
pages and screenshots contain the input's evidence; keep personal exports and their
artifacts outside the public tool. A supplied output directory is reused.

`tests/library_scale_fixture.py` uses seed 20261108 and two profiles:

| Profile | Notes | Entities | Claims | Note links | Export bytes in November run |
| --- | ---: | ---: | ---: | ---: | ---: |
| M | 1,000 | 3,000 | 10,000 | 3,000 | 14,938,129 |
| L | 5,000 | 10,000 | 50,000 | 15,000 | 71,364,699 |

Bodies are approximately 2 KiB, with occasional 100 KiB bodies. Fixtures include
overlapping themes, duplicate labels, isolated notes, directed cycles and a
high-degree hub. They are presentation test records, explicitly labelled synthetic;
they are not a replacement for the verified exporter tests. The smaller
`data-examples/` fixture exercises real note creation, revisions, curation, claims,
review corrections and provenance through existing APIs.

## Live network physics — 2026-12-21

[Live network](../design_decisions/0063-live-network-physics.md) computes
[group positions](../design_decisions/0065-live-network-groups.md) and runs
the forces in an offline worker. Profile L uses all 15,000 records and 65,000
connections in the simulation. Each redraw submits every eligible point.
The viewer samples up to 1,400 background lines, prioritising selected and
nearby connections. Individual arrows and the complete text lists retain
their own evidence. The worker stops when motion settles.

The Linux harness ran at 1500 × 1000 in headless Chromium 151 with WebGL
through SwiftShader and Firefox 153 with Canvas 2D. Each profile and browser
used 20 fresh contexts and one warm context with zero HTTP(S) requests.
The browsers ran one at a time.

| Operation, p95 milliseconds | Chromium M | Chromium L | Firefox M | Firefox L |
| --- | ---: | ---: | ---: | ---: |
| Initial continuous map | 828.7 | 2,555.3 | 971.0 | 2,809.0 |
| Switch to Live network | 73.1 | 145.9 | 166.0 | 325.0 |
| Frame interval while zooming in Live network | 33.4 | 33.4 | 33.4 | 50.5 |

The switch starts with the continuous map already open. It includes automatic
confirmation and two animation callbacks. The warm run checks that positions
change during 90 intervals between callbacks across three inward and outward
wheel sweeps. Callback timing measures scheduling on this host. Display
rates and time to settle depend on the graph and device. The Firefox L run
also measured 50.3 ms at p95 when zooming the fixed map. The previous
Live network measurement on Firefox L was 34.2 ms. These short runs vary
with scheduling and do not establish a speed improvement.

Run `node scripts/test_library_browser.cjs chromium --live-only` for focused
checks of physics, drawing, interaction and offline fallbacks. The
[127-record fixture](../tests/support/live_network.py) has six linked
groups and eight isolated notes. The checks exercise it at 1440 × 900
and 360 × 800, including a return to the original map. These are browser
viewport sizes on a desktop host.

## Whole graph and live zoom — 2026-12-20

The [whole graph](../design_decisions/0062-whole-graph-zoom.md) shows every
record on entry. Both profiles used the offline layout worker. The primary
map draws all eligible points, up to 40 names and up to 300 directed arrows.
The paged connection list stays available independently of these limits.

The Linux harness ran at 1500 × 1000 in headless Chromium 151 with WebGL
through SwiftShader and Firefox 153 with Canvas 2D. For each browser and
profile, 20 fresh contexts and one warm context made zero HTTP(S) requests.
The HTML files were 15,138,900 bytes for M and 71,565,470 bytes for L.
Some browser tests ran concurrently on the shared host.

| Operation, p95 milliseconds | Chromium M | Chromium L | Firefox M | Firefox L |
| --- | ---: | ---: | ---: | ---: |
| Search ready | 731.0 | 1,691.1 | 648.0 | 1,743.0 |
| Initial overview | 1,275.0 | 3,100.3 | 1,123.0 | 3,229.0 |
| Frame interval while zooming | 33.4 | 33.4 | 33.4 | 33.9 |
| Metadata search computation | 3.4 | 14.8 | 4.0 | 12.0 |
| Body search computation | 3.5 | 14.7 | 3.0 | 11.0 |
| Open note and paint | 36.0 | 31.0 | 39.0 | 38.0 |
| Open record on map and paint | 95.3 | 99.3 | 63.0 | 165.0 |
| Switch back to Library and paint | 42.4 | 35.1 | 38.0 | 50.0 |

Search readiness uses the existing startup mark. Initial overview measures
from navigation through the appearance of the map canvas and two animation
frames. Warm measurements include 50 repetitions of each navigation and
search operation after layout. The zoom sample uses 90 intervals between
animation callbacks during three inward and outward wheel sweeps at the map
centre. It measures scheduling under load and does not guarantee display
frame rates on other devices.

## Earlier continuous map with grouped counts — 2026-12-20

The [previous map](../design_decisions/0061-continuous-graph-exploration.md)
showed grouped counts and deferred layout until a record or overview was chosen.

The Linux browser harness ran at 1500 × 1000 in headless Chromium 151 and
Firefox 153. Both profiles completed 20 fresh contexts and 50 warm actions per
browser with zero HTTP(S) requests. Other tests ran concurrently on the shared
host. Those conditions and the different browsers limit comparisons with the
earlier measurements below.

| Operation, p95 milliseconds | Chromium M | Chromium L | Firefox M | Firefox L |
| --- | ---: | ---: | ---: | ---: |
| Initial search screen ready | 674.1 | 1,608.7 | 512 | 1,715 |
| Metadata search computation | 4.5 | 17.8 | 3 | 14 |
| Body search computation | 5.1 | 19.2 | 3 | 15 |
| Open note and paint | 33.2 | 42.7 | 40 | 42 |
| Open record on map and paint | 66.7 | 112.7 | 74 | 175 |
| Switch back to Library and paint | 42.1 | 35 | 45 | 101 |

The warm actions include one first visit to the map. These percentiles do
not isolate the first layout cost or measure the time for a zoom to settle.

## Observed results — 2026-11-08

Reference environment: AMD Ryzen 9 5950X, approximately 32 GiB exposed RAM,
Linux/WSL2, headless Chromium 141.0.7390.37 and Firefox 142.0.1, 1500 × 1000 viewport,
no CPU throttling. Each profile uses 20 fresh browser contexts and 50 warm actions.
The operating-system file cache is **not** cleared between opens.

| Operation, p95 milliseconds | Chromium M | Chromium L | Firefox M | Firefox L |
| --- | ---: | ---: | ---: | ---: |
| Initial search screen ready | 532 | 3,532 | 491 | 1,637 |
| Metadata search computation | 3.4 | 12.7 | 4 | 13 |
| Body search computation | 2.7 | 11.1 | 4 | 9 |
| Open note and paint | 30.7 | 31.6 | 31 | 36 |
| Focus graph and paint | 40.9 | 50.3 | 59 | 73 |
| Switch back to Library and paint | 33.7 | 33.7 | 33 | 45 |

In the November build, no graph instance started on an unselected initial page or a direct Library route.
The subsequently added **Live network** and Focused mode's optional **Live layout**
start only on explicit selection and are outside these measurements.
Local graphs stay within 100 records and 300 connections. Result/connection pages
mount at most 100 rows each. These runs used the default static Focused layout;
they do not measure animation settling time. They meet the provisional
reference-machine targets in [ADR 0047](../design_decisions/0047-unified-knowledge-library-and-graph-exploration.md).

Search computation timings exclude the UI's 120 ms debounce and result painting.
Reader/graph/switch timings include two animation frames. Warm graph measurements
mix the first construction with later changes of focus; they are not 50 cold graph
constructions. Chromium's p95 sampled JS heap was approximately 42 MB / 123 MB for
M/L; Firefox exposes no equivalent through this harness. These samples are neither
peak memory nor total browser resident memory.

Browser checks cover offline operation, shared selection, history, citations, Org
rendering, accepted-only/associated-note filtering, isolated roots, session recents
and a 360 px viewport. Later regression checks also cover spacing, separate motion
settings for each graph mode, reduced motion and a dense synthetic neighbourhood.
Those checks do not replace the recorded scale benchmarks. Manual screen-reader
review and broader device testing remain necessary
before claiming WCAG conformance or universal performance guarantees. There is no
mobile performance promise, and full-network layout is outside the bounded target.

Record new runs when the model, renderer or reference environment changes. Keep raw
results outside the dataset. If payload/startup costs become unacceptable, revisit
optional local serving rather than adding another authoritative store.

## Idle validation

Idle renders at most 20 records/40 connections at rest and a 40/80 union during
travel. Coordinates persist for all discovered records, bounded by the snapshot's
record count, and are released on Exit. The measurements above predate Idle and do
not establish animation or long-session performance.

The model checks exercise 10,000 synthetic selections, long chains/cycles, content-free
bridges, provenance selection and retained geography after more than 200 discoveries.
Another 6,000 steps across 12 reproducible generated graphs verify filtered adjacency,
parallel edges, self-links, repeated labels, missing endpoints, chain termination and
input immutability. Content checks retain evidence qualifications, skip missing source
records and exclude summaries outside the chosen content filters.

The phase clock checks pause/resume progress and remaining reading time, duplicate
starts, cancelled arrivals, rendering errors, delayed frames, reduced-motion completion
and drawing time within phase timing. These fast checks run through `just check`
when Node.js is available; a missing Node.js executable is reported as a skipped test.

The browser suite checks actual vis-network camera coordinates along an existing
edge, unchanged world coordinates, fixed zoom, progressive node/edge opacity and
screenshots at focus, reading, mid-travel and arrival. It exercises several connected
steps, a missing-excerpt bridge, a cycle, a disconnected region and a dense hub.
It also retains accelerated repeated-visit, visibility, reduced-motion, empty/singleton,
full-screen, separate-window and manual-context restoration checks. Outbound HTTP is
blocked and reported, and the embedded model is compared before and after traversal.

For Idle changes, run `just check`, `just test-idle chromium` and `just test-idle firefox`.
The browser recipes require the optional external Playwright installation described
above and run `node scripts/test_library_browser.cjs BROWSER --idle-only`.
`scripts/test_idle_browser.cjs` supplies the cinematic canvas checks; it is loaded by
that runner. These synthetic fixtures are browser projections, never authoritative
knowledge records. Screenshots are written to the runner's temporary artifact folder.

The lifecycle cases cover depth changes during a region fade, filtering all records
out during travel and recovering, hidden-window suspension mid-journey, reduced motion
while paused, keyboard source inspection, Space/Escape and full-screen denial. Exit,
browser Back and explicit view switching restore manual coordinates and selection
without allowing cancelled phases to overwrite them. Repeated entry reuses one canvas
and renderer. An eight-hour accelerated run in reduced-motion mode checks that actual
displayed notes continue changing while DOM elements, history, recents and coordinate
caches remain bounded; this is a functional endurance check, not a heap benchmark.

On 2026-11-09, `just check` passed all 528 tests. The expanded Idle browser suite
passed in Chromium and Firefox, including canvas movement, progressive label pixels,
stable world coordinates, interrupted transitions and eight accelerated hours in each
browser. The full Chromium Library suite also passed before this test expansion.
These are functional results, not frame-rate or memory benchmarks.

The real-time eight-hour soak, reference-machine frame/heap budgets and physical
second-monitor/screen-reader assessment in ADR 0048 remain outstanding. Accelerated
checks do not establish leak freedom, sustained animated frame rate or those performance targets.
