# Current architecture

KNOT is one Python application organised into feature packages. Local files hold
the authoritative knowledge; an in-memory Oxigraph store supplies a query view.
There are no separately deployed services or mandatory model providers.
An explicitly started loopback session can serve the Library editor; offline exports
and CLI/MCP workflows remain independently usable.

```mermaid
flowchart LR
    CLI[CLI and MCP] --> W[Writing, curation and review]
    W --> D[(Dataset files)]
    D --> Q[Query projection]
    Q --> R[Retrieval and discovery]
    R --> CLI
    Q --> V[Verified offline snapshot]
    V --> G[Graph with continuous zoom]
    V --> L[Knowledge Library]
    V --> A[Guided questions and evidence]
    V --> P[Review queue and history]
    P -->|Confirmed in local app| W
    Q --> S[Owner-local SELECT preview]
    V --> I[Ambient Idle exploration]
```

This diagram shows data flow, not every Python import. The complete storage
retention rules are in [datasets](datasets.md).

## Component ownership

All implementation paths are under `src/knot/`.

| Package | Responsibility |
| --- | --- |
| `writing/` | Dataset setup, note publication, draft validation, interactive workflows, navigation and Git sync |
| `curating/` | Owner source resolution, candidate validation and publication, preferred labels and evidence accounts |
| `reviewing/` | Assertion decisions and event publication, imported entity decisions and recovery |
| `ingestion/` | Archive inventory, conversion and framework extraction |
| `graph/` | Graph loading, review replay, revision grants, note projections, organisation and theme review |
| `evidence/` | Note schemas and verified histories, exact source bytes and locators, revision budgets and transitive source pins |
| `retrieval_engine/` | Retrieval coordination, graph/text search, discovery, selection and response budgets |
| `evaluation/` | Typed coverage rule, scoped views, input manifests, deterministic receipts and CLI |
| `interfaces/` | CLI dispatch, MCP adapters, owner-local app, text and task clients |
| `interfaces/text_client.py` and `presentation/text_client.js` | [Versioned owner contract](reference/python-api.md#owner-local-text-clients) for other applications |
| `presentation/` | Verified offline snapshots, Library, Graph, Questions, Review, Idle and the legacy viewer |
| `diagnostics/` | Integrity/quality diagnostics and benchmark interfaces |
| `shared/` | Dataset configuration, publication locks, generation checks, file operations, text extraction, RDF terms and vocabulary |
| `_compat/` | Historical import and module-command aliases |

Internal imports use the owning feature package. Historical paths such as
`knot.notes` still reach the same implementation. The
[architecture tests](../tests/test_architecture.py) check for cycles between
modules and between packages, including imports inside functions, type checks
and the CLI dispatch table. See [ADR 0075](../design_decisions/0075-acyclic-package-dependencies.md).

### Notes and evidence

`evidence/revisions.py` checks immutable manifests, bodies and history. The
registry determines which revisions were published. `writing/notes.py` owns
the atomic registry update. If a competing note was published after navigation
validation, the writer checks the caller's expected registry token first, then
revalidates the navigation under lock before accepting a new declaration.

`graph/assertions.py` loads RDF and replays reviews independently of notes.
`graph/note_projection.py` builds current and historical note RDF.
`graph/note_sources.py` separates searchable heads from revisions needed only
to verify provenance. `graph/query.py` composes the full owner view.

`graph/access.py` implements the existing `interfaces.access.AccessScope`
contract. The evidence reader works with the supplied projection and cannot
fetch additional heads or widen a grant. Only the owner curation adapter can
add a named revision for checking its pins.

Retrieval loads the assertion files and replays the predecessor chain once.
It copies that history in memory, removes inactive triples from the copy and
then resolves accepted identities. A request checks mutable graph, review,
ledger and overlay inputs before and after resolution, including late reads by
ranking or discovery. Registry and selected file versions detect publication
during the read. Immutable bodies and manifests still require their recorded
hashes. A changed generation raises `DatasetChanged` and callers must retry the
whole request. The check never walks denied note histories or source trees.

### Workflow boundaries

`writing/authoring.py` and `writing/curation_workflow.py` coordinate terminal
workflows using `writing/console.py`. Non-interactive callers can use
`writing/drafts.py` for validation, warnings and resumable publication, and
`writing/source_choices.py` for source selection data and provenance review
text. Existing imports under `interfaces/` still work.

The note CLI dispatches parsed commands to functions. The guided workflow uses a
small editor table while keeping publication, confirmation and recovery together.
Optional command modules remain lazily loaded.

`interfaces/investigation.py` is an opt-in client coordinator around an existing
MCP connection and a host-supplied async model callback. Its single-use in-memory
state separates research open, research closed, finalisation and complete. It
checks cumulative read budgets before dispatch and preserves complete MCP replies
for one final synthesis decision within the original execution limits. The MCP
server remains stateless. Other hosts and direct calls bypass this coordinator.
`interfaces/mcp_results.py` measures the same encoded tool results for both.
Source verification stays with existing tools, and generated answers remain
unverified exploratory output. See [usage and enforcement boundaries](investigation.md).

`diagnostics/quality.py` coordinates the audit. `graph_audit.py` replays and
counts review events and checks authoritative source registrations before
adding note metadata. The owner audit passes verified histories to
`graph/note_sources.py` for a single evidence projection. Scoped retrieval still
selects permitted revisions before reading manifests. `names.py` checks names
and relationship semantics, and `reports.py` assigns stable finding IDs and
compares reports across runs.

`retrieval_engine/routing.py` selects an engine for the service and CLI.
`search.py` coordinates ranking and selection. `sections.py`
locates verified text with its original offsets. `packages.py` groups candidates
with their supporting evidence and qualifications before `selection.py` applies
the response budget. Discovery keeps candidate references scoped to one request.
See [ADR 0049](../design_decisions/0049-explicit-workflow-and-presentation-boundaries.md).

Synthetic test support lives under `tests/support/`; operational developer scripts
live under `scripts/`. Private experiment runners and outputs have been retired;
[ADR 0042](../design_decisions/0042-retire-experiments-and-export-tool-only.md)
summarises their outcomes and the code-only export boundary.

## Knowledge contracts

Notes have stable logical IDs and immutable, manifest-addressed revisions. Exact
body bytes live in content-addressed source snapshots. The registry records committed
membership; unreferenced files are not automatically published knowledge.

Each structured assertion has its own named graph and provenance. Origin, review
status, lifecycle and knowledge kind are distinct. Review events replay against
original assertion content before accepted identity mappings project canonical
endpoints. Presentation names and theme membership do not rewrite those assertions.

Retrieval filters permitted sources before ranking and traversal, verifies evidence,
and returns complete evidence packages under explicit budgets. Missing context is
reported as omissions. An MCP grant limits returned information; it is not an
operating-system sandbox for the local process.

The [evaluation pilot](evaluation.md) reads original assertions after review replay,
enumerates a declared finite scope and reuses source verification. It does not use
ranked retrieval as evidence of completeness. Its first rule runs through the
owner CLI and read-only `knot_evaluate` MCP tool. Scoped calls use a granted-source
view and return unknown for missing mappings. The permitted view and verified
source hashes are rechecked before returning a receipt; evaluation writes no
knowledge or reviews. Output limits produce abstention rather than partial proof.

[Decision explanations](explanations.md) reuse curated-note revisions through
`evaluation/explanations.py`. Owner-local previews and explicit approval/withdrawal
events are separate from assertion reviews; they share the existing review lock.
`knot_explain` is read-only and returns approved wording, its sources and scoped
freshness. It cannot publish or approve knowledge. Per-request event chains and
the permitted source view are rechecked before answers are returned.

## Dataset and presentation boundaries

Dataset paths are resolved at CLI boundaries from explicit arguments, environment
or user configuration. Core APIs continue to accept paths directly. Dataset setup
creates local files; Git is optional synchronisation using the same files. The
launcher preserves the caller's directory. See [ADR 0043](../design_decisions/0043-local-datasets-and-optional-git.md).
`shared/storage.py` owns the managed-path guard: resolve the selected root, reject
symlinks and traversal within it, and apply the same policy at read/write boundaries.
Setup and refresh also inspect managed path metadata. Explicit export destinations
remain independent of the selected dataset.

[ADR 0074](../design_decisions/0074-coherent-local-reads-and-reviews.md)
describes the local read and publication boundaries. A shared lock on the
dataset directory allows retrieval and single-resource writers to overlap.
Exclusive operations include imported identity changes, recovery and Git
checkout. Conflicts stop with a retry or an explicit recovery instruction.
Readers never repair files or change grants. Each request builds a fresh
projection before resolving evidence.

An [identity event](reviews.md#interrupted-identity-review) commits the
catalogue, imported graph, ledger and report together. A private journal
supports owner rollback before that point. Assertion review history remains
append-only. [Explicit reconciliation](datasets.md#when-reviews-and-curation-diverge)
can add a receipt for two independent histories without rewriting either
event chain. Existing histories need no conversion.

`graph.review_event` constrains the RDF each event can contribute before
`graph.review_state` applies it, including on a direct local load.
`graph.review_order` checks receipts and keeps the frontier of the original
predecessors. `reviewing.writer` owns new decisions. `writing.reconciliation`
checks incoming evidence and shares the all-parent history checks in
`writing.git` with sync. Local review replay requires no Git checkout.

[ADR 0047](../design_decisions/0047-unified-knowledge-library-and-graph-exploration.md)
adds one offline snapshot opening in Graph View, with a Library button
for reading and browsing. [ADR 0061](../design_decisions/0061-continuous-graph-exploration.md)
uses one map for record selection and overview.
[ADR 0062](../design_decisions/0062-whole-graph-zoom.md) fits every record on
entry and reveals details continuously. [ADR 0072](../design_decisions/0072-app-and-export.md)
separates launching the app (`knot serve`) from saving a file (`knot export`).
Both use `render_snapshot`. Only the loopback session supplies the controls
to edit notes and save decisions. `knot export --legacy` retains the older
graph-only file format.
The exporter checks input signatures before and after verification and
publishes the completed HTML atomically. The owner server keeps one verified
model in memory. It can reuse that model only for covered source paths and
matching file contents. Approval replaces affected records in a new model
so an earlier response keeps a consistent view. See the
[owner read measurements](library-performance.md#measuring-owner-reads).

[ADR 0070](../design_decisions/0070-viewer-questions.md) adds Questions. Guided
answers use the same claims and pins as the reader. A separate, explicitly
requested SELECT preview in `knot serve` uses the CLI's read projection.

[ADR 0071](../design_decisions/0071-viewer-review.md) adds Review. Every
`knot serve` session accepts confirmed decisions through its authenticated
local endpoint. Correcting one claim and matching a source identity use
separate writers. Both check the displayed inputs before publication.

### Library and Graph module boundaries

| Module | Responsibility |
| --- | --- |
| `interfaces/export_cli.py` | Select the standard or graph-only HTML format for `knot export` |
| `interfaces/library_server.py` | Launch the app and its disposable demo, own the authenticated loopback session, ordinary-note create/save, map preferences, SELECT previews and verified snapshot refresh |
| `interfaces/library_review.py` | Validate owner decisions against the served snapshot and dispatch to the appropriate writer |
| `reviewing/identities.py` and `ingestion/identity.py` | Verify source-scoped identity evidence, regenerate imported binding metadata and retain decisions |
| `writing/graph_priorities.py` | Dataset map preferences, per-choice conflict checks, atomic writes and projection onto included records |
| `writing/examples.py` | Disposable synthetic datasets through the existing authoring APIs; shared by the CLI demo and tests |
| `presentation/library_snapshot.py` | Read projection through existing note, label, provenance and review owners; current/cited bodies, history metadata and input signatures |
| `presentation/library_folders.py` | Resolve optional [dataset folder rules](datasets.md#library-folders) and automatic subfolders within each note theme |
| `presentation/note_records.py` | Verified current-note projection shared with the legacy viewer |
| `presentation/markup.py` | External sandboxed Pandoc conversion and inert HTML allowlist; no source mutation |
| `presentation/library.py` | Offline packaging, atomic publication and command coordination |
| `presentation/viewer_assets.py` | Verified bundled assets and complete software notices shared by both exporters |
| `presentation/browser.py` | Shared local/WSL browser launching |
| `presentation/graph_filters.js` | Existing pure graph filter semantics shared by both interfaces |
| `presentation/viewer_dom.js` | Literal-text elements and buttons shared by both viewers |
| `presentation/viewer.js` and `viewer_inspector.js` | Legacy PyVis controls, selection and evidence |
| `presentation/library_model.js` and `library_exploration.js` | Canonical indexes, search, virtual membership, routes and bounded traversal |
| `presentation/library_dom.js` | Library links, details and pagination |
| `presentation/library_question_model.js` and `library_sparql.js` | Guided matches over the snapshot and equivalent portable SELECT queries |
| `presentation/library_question_pattern.js` and `library_question_builder.js` | Connected conditions, direction, shared endpoints, feasible choices and the visual query builder |
| `presentation/library_questions.js` and `library_question_picker.js` | Question navigation, term choices, results and inline evidence |
| `presentation/library_question_editor.js` and `library_question_files.js` | Explicit query execution, saved questions and local answer downloads |
| `presentation/library_query.py` | Time and size limits for owner-local read-only SELECT previews |
| `presentation/library_review.py` and `library_review_model.js` | Match imported proposals to verified citations and derive the pending queues |
| `presentation/library_review.js` and `library_review_details.js` | Search, queue navigation, source evidence and decision history |
| `presentation/library_review_editor.js` | Local review form, endpoint picker, confirmation and read-only refresh after uncertain writes |
| `presentation/library_search.js` | Search results, filters and collection selection |
| `presentation/library_directory.js` | Virtual paths and shared note identities for the [Library tree](../design_decisions/0067-library-folder-tree.md) |
| `presentation/library_tree.js` | Paged branches, keyboard navigation and revealing the current record |
| `presentation/library_folders.js` and `library_browse.css` | Breadcrumbs, note previews, sorted lists and responsive Library layout |
| `presentation/library_reader.js` and `library_evidence.js` | Readable notes, entities, pinned evidence, backlinks and review history |
| `presentation/library_graph.js` | Layout selection and the vis-network adapter for Branch and Idle |
| `presentation/library_graph_note.js` | Selected note text and filtered, explicit note associations beneath the graph |
| `presentation/library_graph_controls.js` and `library_connections.js` | Graph controls and filters, keyboard list and relationship inspector |
| `presentation/library_map.js` and `library_map_scene.js` | Map lifecycle, camera input, previews, drawing and overview list |
| `presentation/library_map_labels.js` | Name disambiguation, accessible record links and relationship buttons for both maps |
| `presentation/library_clusters.js` | Shared grouping of eligible records and Live network target positions |
| `presentation/library_map_priorities.js` and `library_map_guides.js` | Optional hub and bridge suggestions, saved overrides and label updates without layout changes |
| `presentation/library_priority_editor.js` | Owner-only map preference controls and saves |
| `presentation/library_map_worker.js` and `library_map_model.js` | Offline worker, stable positions, spatial index and dense connection background |
| `presentation/library_forces.js` and `library_live.js` | Fixed-step forces, offline physics worker, drag constraints and session positions for Live network |
| `presentation/library_map_base.js` and `library_map_gl.js` | WebGL point and line buffers, Canvas 2D fallback and context loss recovery |
| `presentation/library_map_layout.js` and `library_map_edges.js` | Camera projection, point selection, label placement and directed edge paths |
| `presentation/library_graph_style.js` | Pure manual and Idle style strategies, including complete mode resets and per-frame fades |
| `presentation/library_layout.js` | Branch spacing and optional vis-network physics |
| `presentation/library_idle_model.js` | Read-only excerpt selection, filtered tour policy, bounded visit history and a cancellable phase clock |
| `presentation/library_idle_scene.js` | Session geography, stable incremental placement, easing and bounded neighbourhood unions |
| `presentation/library_idle.js` | Focus/read/travel sequence, gradual neighbourhood fades, controls and visibility/full-screen handling |
| `presentation/library_navigation.js` | Route transitions, selection, browser history and saved manual context across Idle entry/exit |
| `presentation/library_authoring.js` and `library_editor.js` | Optional modal editor, session requests, draft text, preview, conflicts and refresh after save |
| `presentation/library_organisation.js` | Draft note links and theme memberships, existing-note search and fresh catalogue choices |
| `presentation/library.js` | DOM composition, reader controls and session state |

[ADR 0048](../design_decisions/0048-idle-mode-autonomous-knowledge-exploration.md)
adds manually started Idle exploration. Branch layout shares a vis-network
instance with Idle. The continuous map and [Live network](../design_decisions/0063-live-network-physics.md)
share WebGL and Canvas surfaces, camera input and accessible labels. Live
network keeps moving positions separate from the fixed map coordinates.
Its worker uses [temporary groups](../design_decisions/0065-live-network-groups.md)
to guide the opening motion. The page retains the last painted positions
and the progress of that motion when the worker stops.
The physics worker stops before Idle starts. Idle has its own traversal
and layout state. The navigation controller saves manual context through
shell callbacks on entry and restores it on exit.
Automatic steps bypass ordinary history and recents. Idle does not mutate the shared
knowledge model.

Offline browser modules consume the immutable exported model and never write
authoritative files. [ADR 0050](../design_decisions/0050-owner-local-library-authoring.md)
adds a loopback editor using the existing note APIs. Its
session-only snapshot cache is rebuilt when inputs change; a successful save
refreshes the browser's model/indexes while retaining the selected canonical identity.
Exports contain no authoring capability. No database, framework, ontology or parallel
relationship store is introduced. [Synthetic example inputs](../data-examples/README.md) are shared by
the demo generator and tests; generated datasets remain outside the code checkout.

[ADR 0036](../design_decisions/0036-modular-retrieval-and-shared-boundaries.md) and
[ADR 0037](../design_decisions/0037-feature-packages-for-the-whole-application.md)
describe implemented boundaries. [ADR 0024](../design_decisions/0024-modular-local-first-knowledge-architecture.md)
contains broader proposals; its ports, indexes and publication changes are not an
implemented architecture. [Release preparation](release.md) tracks the public-release work.
