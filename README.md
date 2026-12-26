# KNOT

KNOT (Knowledge Network of Observations and Traces) is a local tool for writing
Markdown and Org notes and tracing claims back to the passages that support them.
You can start with plain notes. When you connect them, KNOT keeps the source
revision, your interpretation and the review decision separate.

The core workflows run on your machine without an account, hosted service or LLM.
KNOT is an early-stage [MIT-licensed](LICENSE) project for Linux and WSL.

## Installation

Use a source checkout with Git, Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/)
and [Pandoc](https://pandoc.org/installing.html). Pandoc converts documents and
renders notes when you generate the viewer.

```sh
git clone https://github.com/Iwan-Dyke/knot.git
cd knot
uv sync --locked --no-dev --extra visualisation
./knot serve example
```

This opens KNOT with a temporary community garden project. Try editing a note in
Library, then follow its connections in Graph in the same tab. The demo leaves
your selected dataset alone. Stop it with Ctrl+C to discard the demo changes.

**`knot serve` opens the app.** Add `--no-open` to print the private session
URL without launching a browser. **`knot export` saves a read-only HTML file**
you can open offline. For example, `./knot export example --output garden.html`
creates a fresh copy of the original garden example.

For the notes CLI alone, use `uv sync --locked --no-dev`. To use the viewer and
[MCP](docs/mcp.md) together, include both `--extra visualisation` and `--extra mcp`
in the same sync. The [development setup](#development) includes both.

## Browse your knowledge

1. Zoom in on **Community garden project**. Find the two arrows to
   **Water conservation**. One is **Accepted** and the other is **Unreviewed**.
2. Select the accepted arrow. The quotation says the project explores water
   conservation. The caveat explains why that does not establish any water savings.
3. Choose **Open pinned source** to see the exact passage, then **Back** to return
   to the connection. In **Library**, read *Why the trial is still a proposal*.
4. In [**Questions**](docs/viewer.md#ask-questions), choose **Shared passages**.
   Compare the two readings of the same sentence, then save the question as
   SPARQL or download the answers with their citations.
5. Choose **Decision paths → Edit in builder**. Follow the decision from
   the volunteers to the tank, or [build your own query](docs/viewer.md#build-a-query)
   by adding a condition to any step.
6. Select an unreviewed claim and open [**Review**](docs/viewer.md#review-relationships-and-entities).
   Inspect the source and the reason for the claim. **History** shows the
   earlier correction. Saving review decisions requires `--allow-review`.

![KNOT showing the accepted garden claim, its quotation, caveat and pinned source](docs/graph-evidence.png)

Try **Layout & motion → Live network** to drag records and see how their neighbours
respond. Turn on [Cluster guides](docs/viewer.md#choose-which-names-appear-first)
to prioritise hubs and the records linking groups as you zoom.
Explore the [example tour](data-examples/README.md#explore-the-connected-example)
or the [viewer guide](docs/viewer.md) for search, filters, navigation and Idle.

## Try a note in a separate folder

These commands create a temporary store, save a note and list it. Keep the same
shell open so the commands use the same folder.

```sh
knot_demo="$(mktemp -d)"
printf '%s\n' 'The garden has a new rainwater tank.' |
  ./knot --data-root "$knot_demo/store" add - --title 'First note'
./knot --data-root "$knot_demo/store" list
./knot serve --data-root "$knot_demo/store"
```

The save receipt identifies the note and its immutable revision. Read or edit it
in **Library**. Use **Refresh** after changes from another tool. Stop the server
with Ctrl+C when you finish.

## Choose your dataset

Keep lasting notes outside the application checkout. Choose **one** of these
commands to save a default dataset for the CLI and local tools.

```sh
./knot dataset init ../my-notes
./knot dataset use /path/to/existing-dataset
./knot dataset clone git@github.com:YOUR_ACCOUNT/YOUR_REPOSITORY.git ../my-notes
```

Check the selection with `./knot dataset show`. Use `./knot add` to write a note,
`./knot curate` to connect it to exact passages or `./knot serve` to open the app.
Git synchronisation is optional. See [datasets and backups](docs/datasets.md) before
sharing a dataset or setting up a remote.

[Editing in Library](docs/viewer.md#write-notes-in-the-local-library) is available
by default. Start with `./knot serve --allow-review` to also save [relationship
and entity decisions](docs/reviews.md#review-in-the-viewer). Keep the session URL
private. Use `./install.sh` if you want the `knot` launcher outside the checkout.

For a [read-only copy](docs/viewer.md#graph-and-library-snapshot), run
`./knot export --output library.html`. Keep it private. Anyone with the file
can read the embedded data, including records hidden by filters.

## Customise themes

Try `./knot serve example --visual-theme paper` for a light palette or
`./knot theme use midnight` to remember a dark blue one. [Visual themes](docs/viewer.md#visual-themes)
control appearance. [Knowledge themes](docs/organisation.md#add-your-own-knowledge-themes)
group notes by topic. Library builds subfolders from shared subjects.
You can [arrange a theme yourself](docs/datasets.md#library-folders) in your dataset.

## Documentation

| I want to… | Start here |
| --- | --- |
| Capture, revise and organise writing | [Notes](docs/notes.md) · [Curation](docs/curation.md) |
| Inspect evidence and review a claim | [Retrieval](docs/retrieval.md) · [Reviews](docs/reviews.md) |
| Connect a local AI client with explicit permissions | [MCP](docs/mcp.md) · [Checked answers](docs/checked-answers.md) |
| Understand the implementation | [Architecture](docs/architecture.md) · [Decisions](design_decisions/README.md) |

The [documentation index](docs/README.md) covers the other workflows and API references.

### Curated knowledge notes

Keep an interpretation separate from its sources and
[cite the passages you used](docs/curation.md#curated-knowledge-notes).

### Source-backed assertion candidates

[Check a proposed relationship](docs/curation.md#source-backed-assertion-candidates)
before publishing it for review.

## Development

```sh
uv sync --locked
uv run --locked just check
```

This installs the development tools and runs Ruff and the synthetic pytest suite.
Use Node.js and Pandoc for full coverage. See [Contributing](CONTRIBUTING.md) for
browser checks, hooks and packaging, and the [release guide](docs/release.md)
for distribution checks. Please follow our [code of conduct](CODE_OF_CONDUCT.md)
and [report security issues privately](SECURITY.md).

## Licence

KNOT's original code is available under [MIT](LICENSE). Notes and source
documents retain their original licences. See the [licence scope](LICENSE_SCOPE.txt) and
[third-party notices](THIRD_PARTY_NOTICES.txt).
