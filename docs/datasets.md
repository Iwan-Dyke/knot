# Manage a personal dataset

A KNOT dataset is a directory containing notes, immutable source revisions,
structured assertions, reviews and organisation inputs. Keep it together when
backing up or moving it. The [software licence](../LICENSE_SCOPE.txt) does not
license its content.

## Select a dataset

KNOT always reads and writes a local dataset folder. That folder can optionally be
its own Git repository, synchronised with GitHub or another Git host. No network
connection is needed for ordinary note capture, retrieval or review.

From a source checkout use `./knot`; after installing the launcher or package use
`knot`. Equivalent setup commands are available through `just dataset`.

```sh
knot dataset init /path/to/new-dataset
knot dataset use /path/to/existing-dataset
knot dataset clone git@github.com:YOUR_ACCOUNT/knot-data.git /path/to/clone
knot dataset show
```

`init` creates an empty dataset, organisation catalogue, generated ontology/view
inputs, `knot.json` version marker, Git ignore rules and byte-preserving attributes.
It does not create a Git repository or a dummy note. Repeating it on a recognised
dataset leaves its files unchanged. A nonempty unrelated directory is rejected;
these commands do not import loose Markdown files or source archives.

`use` selects an existing dataset without modifying it. Existing note registries
and graph datasets are recognised without requiring a new marker. An existing
local Git checkout uses its configured remote. Selection is not a full integrity
audit; use `just quality` when checking an existing dataset.

`clone` accepts HTTPS, SSH (including `git@host:path`), Git protocol, file URLs and
local repository paths. It uses the installed Git executable and your existing SSH
agent/credential helper. Embedded HTTP credentials and command transports are
rejected. It never recursively clones submodules. The destination must not exist;
a failed clone or unrelated repository is removed without changing the selection.
Empty repositories, including those with only README/licence/Git metadata files,
are initialised automatically. The remote repository must already exist: KNOT does
not create GitHub repositories or change their visibility.

Omit the clone destination to use `$XDG_DATA_HOME/knot/datasets/REPOSITORY`, falling
back to `~/.local/share/knot/datasets/REPOSITORY`. An existing destination is never
replaced. Clone/setup selects the dataset only after success; no commit or push is
performed. A failed configuration write leaves the successfully created folder
available for `use` after repairing configuration.

KNOT resolves the folder you select, so the selected root may itself be a symbolic
link. Files and directories managed inside that dataset must not be symbolic links
or use parent traversal. Setup and refresh check these paths, and reads and writes
check them again before use. This prevents a cloned or subsequently changed dataset
from redirecting graph, source, review or catalogue operations outside its root.
Default viewer outputs and authoring drafts follow the same rule; an explicit
`--output` can still select an external export destination.

Refresh checks incoming managed directories for Git symlinks and submodules
before checkout. It also inspects the actual paths after checkout. A local
hook or external edit could still introduce a link during the update. Check
`git status` and repair the link before using the dataset. KNOT rejects
subsequent operations through the link.

### Configuration and precedence

All CLI entry points, including MCP, use this order:

1. Explicit `--data-root PATH` (or `--graph PATH` on commands that expose it, such
   as the legacy viewer; `--graph` names the dataset's `graph/` subdirectory).
2. `KNOT_DATA_ROOT` environment variable.
3. `data_root` in the user configuration.

The configuration is `$XDG_CONFIG_HOME/knot/config.json`, or
`~/.config/knot/config.json`. Set `KNOT_CONFIG` to select a different configuration
file, for example in an isolated integration. Setup saves an absolute path using
an atomic JSON replacement:

```json
{"schema_version": 1, "data_root": "/path/to/knot-data"}
```

The same file can store a `visual_theme` preference set by `knot theme use`.
Dataset setup preserves it. A theme can be selected before a dataset; data commands
still require an explicit or configured dataset path.

Environment overrides remain in effect after setup; `dataset show` reports the
effective selection. A missing selected folder or invalid configuration fails
explicitly. No command silently falls back to `data/` in the working directory.
An explicit path can still create a first note without running setup, as in the
README quick start. A moved dataset needs `dataset use` with its new location.

Relative paths are resolved from the caller's working directory. The installed
launcher keeps that directory; `just` runs recipes from its justfile directory.
Do not commit personal paths or authentication credentials in the tool repository.
MCP resolves the path at startup; restart it after changing the selection. Dataset
selection never changes source grants, write permissions or review permissions.

| Command | Explicit override |
| --- | --- |
| Notes | `just notes --data-root /path/to/store list` |
| Retrieval | `just retrieval get --data-root /path/to/store --question 'learning' --mode text` |
| Curation | `just curate --data-root /path/to/store check /tmp/candidate.json` |
| Reviews | `just review --data-root /path/to/store summary` |
| Knowledge | `just knowledge --data-root /path/to/store show` |
| Quality | `just quality --data-root /path/to/store` |
| MCP | `just mcp --data-root /path/to/store --scope /path/to/scope.json` |
| Local app | `knot serve --data-root /path/to/store` |
| Read-only HTML file | `knot export --data-root /path/to/store` |
| Legacy graph export | `knot export --legacy --data-root /path/to/store` |
| SPARQL | `PYTHONPATH=src .venv/bin/python -m knot.graph.query /tmp/query.rq --data-root /path/to/store` |

Organisation, inventory and migration recipes use the same selection. Their
module commands also accept `--data-root`. `knot serve` reads the dataset directly.
`knot export` defaults to the selected dataset's `views/library.html`.
The legacy viewer uses `views/graph.html` (or `views/frameworks.html` with
`--frameworks`). `--output` overrides these paths. `knot serve example` builds a
temporary synthetic dataset without selecting it. See the [viewer guide](viewer.md).

## Start with notes

After setup, use `knot add` or `just notes add`. Native note capture does not need
an imported archive. A freshly initialised dataset supports organisation immediately.
Older note-only datasets selected with `use` may need an organisation catalogue
before running `just organise`; `use` never rewrites their configuration.

## Files and ownership

All paths below are relative to the selected dataset root.

| Location | Purpose and owning workflow |
| --- | --- |
| `notes/registry.json` | Committed note heads and revision membership, maintained by the note API |
| `notes/revisions/` | Immutable metadata manifests, including authorship, navigation and derivation |
| `sources/` | Exact source snapshots, original documents and preserved transcription evidence |
| `graph/` | Persisted assertions, provenance, framework definitions and guarded projections |
| `curation/` | Imported extraction inputs, identity bindings, preferred labels and evidence qualifications |
| `reviews/events/` | Immutable assertion review events, maintained by the review writer |
| `reviews/explanations/` | Immutable per-request approval/withdrawal chains, maintained by `knot explain` |
| `reviews/identities/` | [Viewer identity decisions](reviews.md#review-identity), with the previous and updated binding and exact citations |
| `reviews/` | Identity decisions and dataset-specific review records |
| `migration/` | Archive inventory, conversion ledgers, retained extracted text and coverage reports |
| `organisation/` | Theme/type catalogue, theme reviews and generated-output hashes |
| `organisation/graph-priorities.json` | Optional map label preferences, saved by the local Library |
| `organisation/library-folders.json` | Optional theme subfolders, edited by the dataset owner |
| `drafts/` | Local resumable authoring drafts; not committed notes |
| `views/` | Disposable HTML exports that can be regenerated |

Generated does not mean disposable. Extracted text can be cited evidence; conversion
ledgers and output hashes protect rebuilds; supplementary graph files are not
recreated by the importer. The in-memory query store and HTML exports are disposable.

### Library folders

[Library organises each theme automatically](viewer.md#how-theme-folders-work).
To change one theme, create **`organisation/library-folders.json`** inside
the selected dataset. For a dataset rooted at `knot-data/`, the file is
`knot-data/organisation/library-folders.json`. KNOT reads it without writing
to it. Keep it with your dataset when backing up or syncing.

Find the theme ID, then list the notes in that theme. Use `note` for a
logical note ID. Subject IDs come from `entities` or `navigation.declarations[].id`.
Use the current ID when an identity has been resolved.

```sh
knot themes list
knot list --theme projects
```

This example uses the public garden's rainwater tank subject. Replace the
illustrative note IDs with your own or omit either `notes` list.

```json
{
  "schema_version": 1,
  "themes": {
    "projects": {
      "automatic": true,
      "notes": ["urn:example:note:project-plan"],
      "folders": [
        {
          "id": "season",
          "label": "This season",
          "subjects": ["urn:knot:entity:00000000-0000-4000-8000-000000000202"],
          "folders": [
            {
              "id": "checks",
              "label": "Site checks",
              "notes": ["urn:example:note:readiness"]
            }
          ]
        }
      ]
    }
  }
}
```

- The project plan stays directly under **Projects**. The readiness note goes
  under **Projects → This season → Site checks**. Exact note choices win.
- Other notes about the tank go under **This season**, including new notes.
  When a note matches several subjects, KNOT checks children before their
  parent and visits sibling branches in file order. The first match wins.
- Automatic folders follow your folders. Set `"automatic": false` on a theme
  to list the remaining notes directly. With no `folders`, that keeps it flat.
  Remove the theme entry to restore the default.
- Only a theme's existing notes can appear in it. Empty folders and absent
  references stay out of exports. A note can have a different path in each
  theme. Folder choices leave notes, claims, access and search ranking unchanged.

Give each folder a nonempty `label` and a stable `id` unique within its theme.
Use a lowercase letter followed by lowercase letters, digits or hyphens.
Keep the ID when renaming or moving a folder so bookmarks still work.
List each note ID and each subject ID at most once per theme.

Choose **Refresh** in the local app or run `knot export` again for an offline
snapshot. No graph rebuild is needed. Invalid settings stop the refresh with
an error. Exported HTML includes the names of occupied folders along with
the underlying notes. Folder choices provide no access restrictions.

### Map priorities

Use [the local viewer](viewer.md#choose-which-names-appear-first) to save these
settings. A dataset with no file uses ordinary placement. This example enables
automatic cluster guides and sets two illustrative overrides.

```json
{
  "schema_version": 1,
  "automatic": true,
  "records": {
    "urn:example:project": "landmark",
    "urn:example:decision": "important"
  }
}
```

Keys are exact logical note or entity IDs. Use the IDs from your own dataset
or an empty object for automatic suggestions alone. Values are `landmark`,
`important` and `normal`. Remove a key to follow the automatic setting.
The viewer computes suggestions when needed and saves only explicit choices.
Records absent from the snapshot keep their choices on disk and are omitted
from the exported settings. Include the file when backing up or syncing the
dataset. Regenerate existing HTML to pick up changes. No RDF rebuild is needed.

## Back up and relocate

Finish active writes before copying the dataset. Back up the registry, all committed
revision manifests, source bytes, RDF, catalogues, ledgers and reviews together.
Preserve byte contents and relative paths. Git users must prevent line-ending
conversion of content-addressed evidence. Dataset `init` and empty-repository
`clone` write `* -text` to the dataset's `.gitattributes`. `use` leaves existing
files untouched, so check byte-preserving rules when selecting an older repository.

After relocation, read representative notes and their history, compare hashes,
inspect reviewed claims and run quality checks. Source locators are dataset-relative,
but authoring drafts pin their original dataset path. Complete drafts before moving
or reconcile them explicitly; do not edit immutable manifests to make paths fit.
Update client paths while preserving existing access grants.

Use the owning API for changes. Do not scan orphaned manifests to reconstruct
registry membership, rewrite old source snapshots, or edit accepted assertion
content in place. A clean quality report establishes integrity, not semantic truth.

## Import and rebuild

Archive inventory and migration are for preserved source imports. They are not
required to capture, save or search native notes. Import requires the appropriate
curation inputs and source inventory; it is not a generic automatic importer for
an arbitrary document folder.

`just inventory` verifies source occurrences. `just migrate` rebuilds imported
assertions and conversion reports, then organisation. When invoking the migration
module directly, run the organisation module afterwards. Older datasets may keep
curation inputs in `migration/`; a partial split between that directory and
`curation/` is rejected. Historical path mappings belong to the dataset's
`curation/relocations.json`.

Rebuilds verify source and previous output hashes and preserve review events and
supplementary overlays. If a different extractor changes the text for an existing
revision, migration stops before writing. Retain the original text and conversion
ledger and reproduce the prior extraction before rebuilding.
Each replacement is atomic; a complete multi-file migration is not one transaction.
PDF/Word extraction can lose layout, tables or image content. Preserve the originals
and inspect those limits rather than treating successful conversion as full coverage.

## Retire duplicate ZIP containers

Only retire a redundant container after verifying every member against its saved
snapshot and successfully rebuilding a temporary dataset copy. In that copy, mark
the verified archive's inventory entry `retired: true`, remove the container, and
rerun inventory, migration and organisation. Compare graph content, evidence and
reviews before applying the same change to the working dataset.

Keep inventory occurrences, source snapshots and extracted text. A missing archive
without a retirement record is an error; retained archives still need matching
hashes. This policy does not authorise deleting original notebook or image evidence.

## Git refresh and push

`knot push` and `knot refresh` operate on the selected dataset's own Git repository.
The legacy `<git-root>/data` layout also remains supported for existing users.
A local-only folder can be used normally; synchronisation requires Git and a remote.

For a cloned empty repository, the first `knot push` asks for a commit message,
commits dataset files, pushes to the configured branch and establishes tracking.
Git's configured author identity and authentication are required. KNOT does not
invent an author or change Git credentials. Refresh an empty remote only after its
first commit. For a manually created repository with just `origin`, the first push
uses the current branch; ambiguous remotes need explicit Git upstream configuration.

`knot refresh` requires a clean checkout and fast-forwards only. It never
automatically stashes, creates a merge or rebases. A fast-forward that would
replace committed sources, extracted text, revisions, review events or receipts stops before
checkout. Clone and refresh reject incoming `.local-runtime` files, including
identity recovery journals. For changes to graph or review files, refresh
checks append-only candidates, rejects decisions inserted through assertion
data and compares changed identity proposals with the importer's projection
of the incoming catalogue. New accepted or rejected bindings require reviewer
and time fields. Unchanged historical entries remain readable. It replays the
proposed chain and verifies the exact passages supporting incoming acceptances
and corrections. For registry changes, every previous head must remain in its
note's verified ancestry. Every newly reachable
revision needs a present, matching UTF-8 body, including intermediate edits.
These checks run against temporary Git blobs. They do not verify
the authorship of Git commits or replace the full `just quality` audit.
In a standalone data repository, refresh cannot update the separate application
repository. Legacy mixed repositories still update their whole branch.

`knot push` displays changes and pending commits, asks for a commit message when
there are changes, and excludes drafts, views, local runtimes and locks. Staged
transient files cause it to stop. If the branch, index or changed files move
while you confirm, inspect the new state and retry. KNOT pushes a specific
commit ID so later local commits remain pending. Keep other Git clients out
of the checkout while staging and committing. Their writes do not follow
KNOT's local locks. A standalone dataset repository should contain
only dataset material; all other committed files and pending commits on its branch
are pushed too. No operation silently accepts claims or resolves note conflicts.
A failed push retains local commits, and retry does not create duplicate commits.
Use a private remote for personal data. See
[ADR 0043](../design_decisions/0043-local-datasets-and-optional-git.md).

### Synchronising from an owner editor

An editor using [`knot.sync/1`](reference/python-api.md#owner-local-tasks-and-synchronisation)
can request a clean fast-forward on a trusted standalone checkout with an
existing upstream. Previewing a push inspects local state. Confirm the file
list, destination and pending commits before publishing. Avoid other Git
writers during the transfer. A failed push can leave a local commit for
your next preview. Use the CLI for setup, mixed repositories or reconciliation.

### When reviews and curation diverge

Commit local work first. A failed push already retained the local commit.
Run `knot refresh --plan` in a clean checkout. It fetches the upstream and
validates both tips and their combined data in temporary folders. It prints the
base, both commit IDs, affected targets and paths. Review the two Git diffs and
the original decisions and evidence. Fetching updates Git's remote references
and object database. The plan leaves the local branch, index and files alone.

If the plan matches your intent, supply the full `local` and `upstream` IDs in that order.

```sh
knot refresh --reconcile LOCAL UPSTREAM
```

This repeats validation, checks the tips again and creates a local two-parent
commit. Inspect the result before separately authorising a push. If a writer
advances either tip, obtain a fresh plan. A remote can advance again after the
last check. An ordinary non-forced push will stop on that divergence.

Keep the original two-parent merge when distributing a join. Clone and
fast-forward refresh compare each incoming receipt with the complete event
sets of both parents at the merge that introduced it. Squashing the merge or
removing its ancestry loses that proof. A later, separate decision can still
change an assertion after a complete join. An exported offline snapshot has
no Git ancestry and cannot independently verify how a receipt was created.

Both fast-forward and divergent refreshes check incoming assertion reviews.
A correction must name the original target and retain its citations, record
kind and framework. It can add exact context using its own evidence records.
An assertion event cannot publish an identity binding. KNOT keeps an explicit
replacement decision as recorded and never infers one from the old assertion.

One side must contain only new assertion reviews, apart from reproducible
organisation files. The other can also append native notes, immutable revisions,
sources or new Unreviewed assertions. Generated organisation files are rebuilt.
Both sides must pass the existing integrity audit. The automatic path refuses
overlapping assertion targets even for matching actions, identity edits, hand
edits to generated files, changes to existing evidence, unrelated application
changes, missing inputs and complex or unexplained forks. Keep both commits and
ask the owner to inspect conflicting decisions and sources. Never change a
predecessor or reuse someone else's review to make a merge pass.
