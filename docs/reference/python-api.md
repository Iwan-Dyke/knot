# Native note and retrieval Python APIs

Run these examples from the checkout with `PYTHONPATH=src .venv/bin/python`.
Replace `ENTITY_IRI` with a resolved entity from your own dataset.

For an opt-in model-independent MCP client loop, see the
[investigation API and callback contract](../investigation.md). This is separate
from the dataset APIs below and retains exploratory, unapproved answer status.

Core APIs take an explicit dataset path. Use the shared resolver when you want the
same selection as the CLI, or pass `Path('/path/to/dataset')` yourself:

```python
from knot.shared.datasets import resolve_data_root
from knot.writing.notes import create_note, note_history, read_note, save_note

root = resolve_data_root()
first = create_note(root, 'A hypothesis I want to revisit.\n')
latest = save_note(
    root,
    first['note'],
    'A revised hypothesis, with its uncertainty preserved.\n',
    expected=first['revision'],
    title='Reflection',
)
read_note(root, first['note'])  # Current committed version
read_note(root, first['note'], revision=first['revision'])  # Original version
note_history(root, first['note'])  # Verified versions, oldest first
```

`create_note` accepts optional `format='markdown'|'org'`, `title`, `author`, `agent`,
`reason`, `entities`, `kind`, `navigation` and `derivation`. Bodies may be strings or UTF-8 bytes; whitespace and line endings are
preserved. Notes need no title, entity or classification. Keep the returned `note`
ID for later operations. Saves require the last observed `revision` as `expected`;
reload after a conflicting save. Omitted format/title/author/entities/kind retain their values;
explicit `None` clears title/author/kind, and `entities=[]` removes all associations.
Unchanged body and note metadata create no
revision. Agent/reason describe actual commits and do not force audit-only saves.
`derivation` accepts the [curated-note provenance object](../curation.md#curated-knowledge-notes) on creation or a curated
revision; curated metadata and source-integrity requirements apply equally to the
API and CLI. Save the curated text under its own note ID rather than revising its source.

Associate a note with zero, one or multiple existing entity IRIs. Select an existing
canonical entity with `just retrieval lookup` first:

```python
linked = save_note(
    root, latest['note'], latest['body'], expected=latest['revision'],
    entities=['ENTITY_IRI'], kind='Thought',
)
```

Add further existing IRIs to `entities` to connect the same text to other projects,
books or concepts. Accepted identity bindings resolve explicit source IRIs to their
canonical targets; matching labels and unreviewed identity proposals do not merge
entities. Unknown entity IRIs are rejected. Association order and duplicates do not
create extra revisions. `kind` uses the existing knowledge kinds, such as `Thought`,
`Observation`, `Hypothesis` or `Question`; its default `None` leaves a note unclassified.

Ordinary revisions use schema version 2, curated revisions version 3, and revisions
with navigation version 4. Earlier manifests stay readable with no
associations/classification and are never rewritten. A real edit creates a new
revision; association/classification edits share the unchanged body snapshot.

Relative to `root`, the registry is `notes/registry.json`; immutable revision manifests
are under `notes/revisions/`. Exact body bytes share content-addressed snapshots under
`sources/revisions/<sha256>/note.txt`. Back up both the registry and preserved
revisions/snapshots. Do not edit those immutable files. Save/revert through the API;
missing or corrupt evidence fails verification.

The normal query loader rebuilds note RDF in the same dataset from one committed
registry snapshot. `urn:knot:notes` contains current navigation; `urn:knot:note-history`
contains immutable revision metadata, original associations and exact source hashes.
Current navigation follows accepted identity bindings without rewriting manifests.
Bodies remain in their original snapshots; they are not duplicated as RDF literals.
For example, the existing `just query <file.rq>` can run:

```sparql
PREFIX k: <urn:knot:vocab:>
SELECT ?entity ?note ?revision ?source ?sha256 WHERE {
  GRAPH <urn:knot:notes> {
    ?note a k:Note; k:associatedEntity ?entity; k:currentRevision ?revision .
  }
  GRAPH <urn:knot:note-history> {
    ?revision k:snapshotPath ?source; k:sha256 ?sha256 .
  }
} ORDER BY ?entity ?note
```

Associations are navigation, with no assertion review status or causal meaning.
No generated note graph files need rebuilding: owner queries reverify committed
manifests and source bytes each time, failing explicitly on corruption. This costs
work proportional to the saved note history. Retrieval builds a separate *eligible
view of the same dataset*, adding only current/permitted source revisions before
source ranking. Assertion review remains independent. No assertions are extracted
or accepted. The CLI supports resumable drafts; a general external-editor working-copy workflow
is not implemented. Drafts are not committed note revisions.

`navigation` records themes, explained note links and source-backed entity
declarations. Omitting it on save retains the existing navigation. To clear a
category, supply its empty list alongside the other categories you want to retain.
These connections never accept claims or resolve identities by matching labels.
See the [navigation contract](../notes.md#themes-links-and-declarations).

Native notes use the existing bounded retrieval API:

```python
from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.service import retrieve

budget = Policy(max_chars=12000)
retrieve(root, linked['note'], budget)  # Complete current note, or an explicit budget omission
retrieve(root, policy=budget, question='What changed my understanding?', mode='text')
retrieve(root, 'ENTITY_IRI', budget, mode='text')  # Associated notes
retrieve(
    root, linked['note'], budget,
    note_revision=first['revision'],  # Exact historical version
)
```

With an entity and question, `mode='hybrid'` combines native passages, existing source
text and graph paths under the same limits and selector. Question-only queries search
all eligible source text without inventing a graph seed. A note seed reads that note;
without a question it returns a complete note unit, and with a question it selects
complete relevant sections. Historical requests select the specified native revision.

Native citations include `native_note` metadata (ID, author, title, kind, format,
creation/save times and declared navigation), body/manifest hashes and exact source
locators. `verification='NativeNote'` verifies text and provenance, not the truth of
the writing. Its source context has `claim_review=null`. Recognised qualifications
within a unit remain intact; cross-section/cross-note qualifications and logical
contradictions are not automatically established.
Curated-note provenance identifies the restatement or synthesis and its input pins
separately from the exact quoted evidence. The curated author is not the original
source author, and source-only curation still has no assertion acceptance status.

The mutable note registry now uses schema version 2: committed heads plus ordered
committed revision membership. A save publishes both atomically. Older registries
remain readable; a real save upgrades their verified index. Before granting native
revisions from an older registry without editing a note, run the owner-local API:

```python
from knot.writing.notes import index_note_revisions
index_note_revisions(root)
```

This verifies the old committed ancestry and replaces only the registry. Immutable
bodies/manifests and assertion reviews are unchanged. MCP never runs this write.

## Owner-local tasks and synchronisation

Use an explicit canonical dataset `Path` with whole-dataset owner permission.
Both interfaces are local Python calls. Neither exposes a network listener or
changes the selected dataset or MCP grants.

- `knot.interfaces.task_client` advertises `CONTRACT == 'knot.tasks/1'`.
  For a `project(root, update)` decision supply the displayed `id`, `revision`,
  `expected` checklist head and `command`. Only `complete` accepts an optional
  `completion_note`. Require `COMPLETION_NOTE_LIMIT` before offering it. Older
  builds ignore extra fields. Omit the field to skip. Otherwise send one
  nonblank plain line up to the advertised 500 Unicode characters. On success
  a completed row returns that text separately from its source and reason.
  Read the projection again on `conflict`.
- `knot.interfaces.sync_client` advertises `CONTRACT == 'knot.sync/1'`.
  `preview(root)` returns `sync_clean` or `sync_review`. Show the remote alias
  and branch, note titles, complete file changes, commit message and pending
  commits before asking for confirmation. Titles come from changed local note
  heads and do not summarise pending commits. Pass only the reviewed `token`
  to `push(root, token)`. A successful publish returns `sync_pushed`. Recheck
  `sync_changed` with a fresh preview and a new confirmation.
- `pull(root)` returns `sync_pulled` after a clean guarded fast-forward or an
  already up-to-date checkout. `sync_dirty` means local changes prevented the
  pull. `sync_setup` requires the owner to check the standalone repository and
  upstream. On `sync_failed` inspect local state before any retry. The
  interface returns no raw Git errors, credentials or remote URLs.

Transfer commands run the owner's configured Git. Call them only after an
explicit request, in a trusted checkout with a private upstream. A preview
token checks freshness and cannot grant access. Callers must protect file
names, titles and commit subjects as private data.

## Owner-local text clients

Trusted, local editors can use `knot.interfaces.text_client`. Require
`CONTRACT == 'knot.text/1'` before reading or writing. This interface
discloses the owner's full Library. It has no remote transport and grants
no MCP access. Always supply an explicit, canonical, existing dataset root.

- `snapshot(root, since=None)` returns `(signature, model)` or `None` for
  a covered, unchanged signature from that same root. A null signature
  requires a fresh read. `Changed` means retry. `Incompatible` requires a
  compatible installation. `WATCH` supplies relative refresh hints.
- The model is the schema 1 text snapshot below. Use `local_name` for
  predicate labels and `passage(pin)` for revision, offset and quote.
  Missing locations have no passage identity.
- Pass `question_input(model)` unchanged to `questions.create` from
  `ENGINE_DIRECTORY / 'text_client.js'`. Check its CommonJS `contract`
  against the same identifier. `run`, `example`, `plan` and `all` use
  the Library engines. The public `questions` helpers handle verb labels,
  object and passage identity and choice filtering. `pattern` provides
  step validation, removal, presets, review matching and the step limit.
  `select` produces the same read-only query as the Library.
- `create(root, body, note=…, format=…, title=…, agent=…)` and
  `save(root, note, body, expected=…, agent=…)` return the saved revision.
  Both accept a reason. Reuse the same note ID and fields after an uncertain
  create. `IdentityTaken` rejects a different write. Keep the draft on
  `Conflict` and compare `current` with the observed revision. `DerivedNote`
  requires the curation workflow. Neither operation changes review status.

Version 1 permits additive fields and operations. Older installations can
lack `evidence`, `source_pin`, local `select` or Node `createForces`. Check each
operation you need before opening the dataset. An absent operation requires
a compatible installation. Incompatible changes to the snapshot projection,
question surface or write semantics require a new identifier in both runtimes.
The package version is independent.

### Working with a verified model

```python
from pathlib import Path
from knot.interfaces import text_client as client

if client.CONTRACT != "knot.text/1" or not callable(getattr(client, "evidence", None)):
    raise RuntimeError("Incompatible KNOT text client")
root = Path("/absolute/owner/dataset")
signature, model = client.snapshot(root)
for claim, row in model["claims"].items():
    if row["evidence"]:
        passage = client.evidence(model, claim, 0)
        print(passage["revision"], passage["quote"])
        break
```

The caller owns a read-only view. Discard it on `Changed`. An uncovered
signature is `None`. Use a fresh snapshot for each operation in that case.
Keep the model private and use [MCP](../mcp.md) for restricted readers.

| Schema 1 field | Supported contents |
| --- | --- |
| `manifest` | Schema version, generation time, counts and fingerprint coverage |
| `notes` | Current notes by ID with revision, title, author, format, body key, entities, navigation and history |
| `entities` | Entities by ID with titles, aliases, types and themes |
| `relations` | Directed claims, associations and navigation links with IDs, endpoints and labels |
| `claims` | Active claim IDs, endpoints, predicate, origin, status, lifecycle, rationale and ordered evidence |
| `sources` | By revision with `sha256`, `text_sha256`, body key and source metadata |
| `bodies` | Verified `text` and an empty `html` mapping, addressed by the opaque body key on the note or source |
| `themes`, `reviews`, `historical_claims` | Display themes, original decisions and historical claims |

Read body text through its body key. Keep `sha256` and `text_sha256` for
verifying the original bytes. Identical UTF-8 bytes can represent an import
with a byte order mark or a native note with a literal leading U+FEFF.
Those decoded texts have different Unicode offsets. Treat body keys as
opaque when applying deltas. Start with a full snapshot after changing
the installed client or dataset. A verified passage requires an
unambiguous source and locator.

`evidence(model, claim, index)` resolves a zero-based citation from either
active or historical claims. The result contains `id`, `revision`, `quote`,
the full verified `text`, both digests and the original `character_offset`.
Missing offsets remain null. The lookup uses the snapshot's cited revision.
A subsequent note edit leaves that passage unchanged.

For a fresh exact pin use `source_pin(root, revision, quote, character_offset)`.
KNOT verifies the immutable source, its representation, Unicode offset,
one-based line and derivations. Keep the snapshot and text digests distinct
for extracted representations. Neither read changes any review.

### Questions, local SELECT and motion

```js
const client = require(modulePath) // ENGINE_DIRECTORY / 'text_client.js'
if (client.contract !== 'knot.text/1') throw Error('Incompatible KNOT')
const index = client.questions.create(input) // question_input(model)
const spec = { ask: 'dependencies' }
const { rows, partial } = index.run(spec)
const query = client.select(spec)
```

Guided questions support `claims`, `dependencies`, `decisions`, `shared`,
`earlier`, `citing` and `about`. Supply `record` for the last two and
optionally `revision` for citations. Claim filters include `subject`,
`predicate`, `object`, `review` and `origin`. For connected conditions
use `steps` with `from`, `predicate` and optional `reverse` and `target`.
`index.plan({ask: 'claims', steps: []}).choices()` supplies the first
condition's choices. Retain `partial` and the optional result width.
Map a row pin to `evidence` with `claim.id` and its index in `claim.evidence`.

JavaScript generates SELECT text. Python
`select(root, query, expected=signature)` runs it with the viewer's limits
of 64 KiB input, 64 columns, 250 rows, 2 MiB of rows and 15 seconds.
Updates and federation are unavailable. The returned table has `columns`,
`rows` of RDF terms or null and `partial`. A term carries `type` and `value`,
plus literal `datatype` and optional `language`. A mismatched signature
raises `Changed`. Omitting it starts an independent read. Never combine
unpinned rows with an older model.

For local layouts, `client.createForces(world, links, { aspect })` accepts
a normalised Float32Array of x/y pairs, a Uint32Array of endpoint index
pairs and a positive aspect. The returned function updates positions in
place and returns whether motion continues. Call `step(100)` for normal
spacing or `step(100, { index, x, y })` to hold a point. Clients own the
schedule. The engine needs no text or network access.
