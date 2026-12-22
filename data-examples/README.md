# Synthetic example knowledge

These invented notes are part of KNOT's MIT-licensed examples. They contain no
personal knowledge. The demo and browser tests use the same files.

Open the examples directly in one browser tab.

```sh
knot view example
```

This builds a fresh disposable dataset in the system temporary directory. The
printed HTML path stays available after the command finishes. It does not read or
change your normal dataset selection. Add `--no-open` to export without launching.
These inputs are included in installed packages as well as source checkouts.

To keep an example dataset in a folder of your choice from a source checkout:

```sh
just example-data /tmp/knot-example-data
./knot view --data-root /tmp/knot-example-data --output /tmp/knot-example.html
```

Pandoc and the viewer extra are needed to generate the HTML. The finished file
opens offline without Python or Pandoc. The generator refuses a nonempty destination
and does not select it as your normal dataset, commit, push or change personal data.

`knot view example` opens the graph on **Community garden project**, with its
ring marking the starting record among all 14 points. Ordinary `knot view`
opens the whole graph with no record selected. An explicit URL fragment or
`--focus SEARCH` overrides the demo's starting record.

The generated collection contains eight notes and six entities, with nine active
source-backed claims plus saved note links and associations. Markdown and Org,
overlapping themes, an isolated question, two curated notes with exact citations,
revised source text, an accepted claim and an unreviewed correction are included.
Review events are synthetic demonstration decisions, made only in this new dataset.

## Explore the connected example

1. Start at **Community garden project**. Its graph connects the proposed trial,
   water conservation, a tank dependency, volunteers and associated notes.
2. Zoom towards **Rainwater trial**. Follow the circle for the action and
   inspect **depends on** to see the tank dependency. Choose **Open pinned source**,
   then use Back to return to the same inspection.
3. At **Community garden project**, compare the **Accepted** and **Unreviewed**
   arrows to **Water conservation**. Each has its own rationale. Use
   **Connections** to find either one if the drawing is crowded. Try
   **Overview** to see the surrounding network and Back to return.
4. Open **Why the trial is still a proposal** in Library. Its synthesis cites the
   proposal, decision and readiness check; open the pinned sources to verify them.
5. Read **An independent question** for the deliberately isolated case. The note
   has no saved connections. Other records on the map have no arrows to it.
6. In **Questions**, choose **Dependencies** and select **Rainwater tank** under
   **Object or value**. Both the project and the trial depend on it. Choose
   **Decision paths** to follow the volunteers' decision through to the tank.
   Each step has its own evidence. Choose **Edit in builder** to change a step.
7. [Build a query](../docs/viewer.md#build-a-query) for a project that depends
   on a tool and relates to a concept. Save the query and reopen it to check
   both matches.

The scenario distinguishes proposals and dependencies from completed work. It does
not claim the trial happened or water was saved. Multiple notes in this scenario
are not independent corroboration.

## Extend the fixtures

Edit the example inputs here to extend the shared demo; use the existing authoring
APIs in `knot.writing.examples` to generate authoritative records.
`scripts/example_data.py` delegates to that same generator for development use.
Include new input files in `pyproject.toml` so installed packages have the same demo.

Generated datasets and HTML belong outside this directory. Tests always generate
their own temporary copy.

For an explicitly generated dataset, run `just quality --data-root /tmp/knot-example-data`.
The quality audit includes entity types declared in **current native notes**, even
when they have no corresponding raw TriG type assertion. It does not treat retired
declarations from historical revisions as current types. Any remaining
`untyped_endpoint` warning needs investigation rather than an automatic merge
or inferred type. Source integrity errors remain separate from editorial warnings.
