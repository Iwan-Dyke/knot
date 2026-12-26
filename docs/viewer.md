# Browse the Library and explore the graph

Run commands from the repository root after [setup](../README.md#installation).
Examples use the selected dataset; see
[dataset selection](datasets.md#select-a-dataset) for external folders. Replace
uppercase identifiers with values returned by your own dataset.

## Graph and Library snapshot

Install Pandoc separately and the `visualisation` (or `dev`) extra, then run:

```sh
knot view
just visualise
knot view example
knot view --data-root /path/to/dataset --output /tmp/knowledge.html --visual-theme paper
```

`knot view` and `just visualise` generate and open one browser tab. The **Library**,
**Graph**, **Questions**, **Review** and **Idle** buttons switch within that tab. Use `--no-open`
to generate without launching a browser. `knot browse` and `just browse` retain
export-only defaults, with `--open` available explicitly.

The first export formats up to four notes at a time. Opening the same export
again checks its contents, the dataset, the viewer and the selected settings.
When they match, KNOT opens the existing HTML. After a note edit, KNOT rebuilds
the snapshot and runs Pandoc only for new or changed text and formats. Datasets
with source paths outside the standard data directories get a fresh verification
on every open. Updating Pandoc or KNOT's markup renderer triggers fresh conversion.
A small verification receipt lives in `$XDG_CACHE_HOME/knot/library`
(by default `~/.cache/knot/library`). Deleting the receipt or the HTML causes a
full export on the next open.

The default output is `views/library.html` under the selected dataset.
**Graph** opens with the whole network in view, including isolated records.
You can search or open Library while the map is being laid out. The synthetic
demo selects the garden project on this map. **Library** opens the same record
with search beside the reader and context below the text. An explicit Library
URL fragment opens the reader directly. Browser Back and Forward restore
selection, filters, branches and view state within the session.

`knot view example` builds a fresh synthetic dataset in the system temporary
directory, ignoring the selected dataset without changing its configuration.
Its generated HTML stays there after the command exits so the browser can read it;
the printed path identifies the disposable folder. The example inputs are bundled
with package installations too. An explicit `--data-root` cannot be combined with
`example`. Use `--focus "Example project"` or `just visualise "Example project"`
to prefill search; this does not exclude records from the export.
An explicit `--focus` also replaces the demo's automatic starting selection with
search. The [example tour](../data-examples/README.md#explore-the-connected-example)
shows dependencies, decisions, note links, evidence and the deliberately isolated note.

The default viewer accepts `--data-root`, `--output`, `--visual-theme`, `--focus`,
`--open` and `--no-open`, plus the optional example/search argument. Use the page's
filters for review status, origin, kind, type and topic. Export-time `--graph`,
`--accepted-only`, `--theme`, `--kind`, `--no-themes` and `--frameworks` belong to
`knot view --legacy`; they are not options on the Graph/Library exporter.

## Read in Library

Choose **Library** to keep reading the record selected in Graph. With no selection,
Library opens the folder tree beside **All notes**. Open a note directly from its
preview, or expand a folder to see the notes together. In the public example, try
**Subjects → Community garden project → Community garden plan**. With a note open
you can expand other folders while keeping your place in the text. Choose
**Show current** to reveal the open record again. Use the path above the title to
return to a list, or **All notes** to see every note.

On a narrow screen, the tree and reader each use the full width. **View list**
shows previews and sorting. While reading, **Browse notes** opens the tree or the
last search. Choose another note or use **Back to reading** or Escape to resume.

- **Subjects** groups notes by explicit associations with projects, people and
  other entities. **Note kinds** groups notes by their saved kind.
- Under **Themes**, open a topic to see related subfolders and individual notes.
  **Unfiled** holds notes with no theme, associated subject or kind.
- A note can appear in multiple branches. Each folder counts it once. Every
  path opens the same record. Browser Back, Forward and bookmarked folder links
  work offline. A direct link without a folder reveals the note under **All notes**.

Tab into the tree once. Use Up and Down to move, Right to expand or enter a
folder and Left to collapse or move to its parent. Home and End reach the first
and last visible rows. Type the start of a name to jump among visible rows.
Enter or Space activates a row. The asterisk key expands sibling folders.
Use the numbered page controls for long branches. Lists with over 100 entries
offer **Find in this folder** to filter titles. Sort notes by title, most recent
change or creation date. Subfolders stay above the notes.

### How theme folders work

When a theme has subfolders, the initial **All notes** tree leaves branches
closed so you can see the themes without scrolling past a list of subjects.

Try **Learning** and **Projects** in the garden example. Each has four notes.
Three belong to both themes. The list shows the title unique to each first,
then groups the shared titles under **Also in**. Follow the other theme's name
to compare them. A theme with subfolders shows shared membership on individual
note previews instead. **Note kinds** remains available separately.

For themes with at least five notes, Library looks for shared subjects, then
other themes explicitly selected on those notes. It favours subjects that
divide the theme into similarly sized sets. A folder needs at least two
unplaced notes and must leave at least two of the theme's notes outside its
membership. Each note appears once per theme. Any remaining titles stay
directly visible. A theme without a useful split stays flat.

You can [name and nest your own folders](datasets.md#library-folders), put
specific notes at the top level or turn off automatic grouping for one theme.
Older bookmarks to a theme's kind still open that list. A bookmarked note
follows its current folder within the theme.

### Search and read

The Library includes standalone and unclassified notes, overlapping theme groups,
entity-type groups, recently created/modified notes and title/alias/body search.
Open **Search options** for filters, recently viewed records and **More note
collections**. Switch between **Results** and **Folders** to browse without
clearing a search. From a theme's note search, **Folders** reveals that theme
and keeps an open note in place. Filters apply to results. Folders still show all included
notes. **Clear all** resets the query and search filters. In the reader,
**Reading options** contains the exact source view
and text size controls. **Revision history** includes the current revision ID.
Groups are virtual navigation paths. One note keeps one identity even when several
themes include it. Recently viewed items stay in memory and reset on reload/close;
KNOT writes no browsing history to the dataset or browser storage. The browser may
retain its own URL history.

Markdown and Org are rendered through sandboxed Pandoc (tested with 3.1.3) and a
restricted HTML allowlist. Use **Exact source** for the preserved text; unsupported
conversion falls back to source display. External images, executable/raw HTML and
arbitrary file links are not loaded. Web links open only when deliberately selected.
No Pandoc code is included in the resulting HTML.

Current note bodies and older bodies needed by citations are included. The revision
timeline shows other committed versions as **not included**, with all history still
preserved in the dataset. Pinned source navigation never silently substitutes a
newer revision. Context separates author-declared links from claims, shows original
and curated authorship, and retains review, origin, lifecycle and correction history.
Binary originals are not embedded; extracted/transcribed source text is labelled.

Select a result or navigation entry to read it. **Formatted** and **Exact source**
switch between rendered and preserved text; **A− / A+** adjust reading size.
Use **Evidence & links** to jump below the text to the context panel.
Open **Record details** for the canonical ID and entity typing qualifications.
The context panel provides outgoing links, backlinks, related entities, source-backed
claims and historical corrections. Expand a claim or citation for its evidence;
**Open pinned source** reads that exact included revision. An entity's reader lists
its associated notes and literal attributes. **Explore connections** selects that
record on the graph. **Read in Library** on that record
restores your folder path, reading options and position. Use Back to retrace
other records or an open source. Graph filters stay in place between views and
do not limit Library evidence or grant access.
Offline exports are read-only. Use the optional local Library below to edit ordinary
notes or enable [Review](#review-relationships-and-entities) to save decisions.
Source-backed curation remains available through the CLI or authorised MCP workflows.

## Ask questions

Use **Questions** to find exactly which claims match a question and read the
passages behind them. Try `knot view example`, then choose **Questions → Shared
passages**. Two claims cite one sentence in an earlier revision. Select each row
to compare its rationale, review status and origin. **Open pinned source** opens
that revision in Library and highlights the quotation when its recorded location
matches the text. **← Questions** or browser Back restores the row and scroll
position.

Entering from a selected entity shows claims where it appears on either side.
Entering from a note shows claims citing it, including earlier revisions.
Starting from a pinned revision restricts the citations to that version.
Without a selection, **Build a query** opens with all eligible claims.

### Build a query

Try asking which projects depend on a tool and also relate to a concept.

1. In the garden example, choose **Questions → Build a query**. Set **Any
   subject** to **Any Project**, **Any relationship** to **depends on** and
   **Any object or value** to **Any Tool**. Results update after each choice.
2. Choose **Add condition**. Under **Continue from**, select **Start · Community
   garden project**. Choose **Outgoing → relates to**. Set **Any result** to
   **Any Concept**. This checks both conditions on the same project.
3. Compare the two matches. Both depend on the rainwater tank, but the two
   claims about water conservation have different review decisions. Select
   a step to see its quotation and rationale.

To follow a chain instead, continue from the result of an earlier step.
Choose **Incoming** to work backwards. The answer always shows the original
direction of the claim. You can also open **Dependencies** or **Decision paths**
and choose **Edit in builder** to start from a working query.

Each of up to six steps must match. Pick a declared type or search for an
exact name, alias, identifier or value. The choices reflect the matching
claims. **Review & origin** applies to every step and keeps the review
decision separate from whether a claim is explicit or inferred. Select a
relationship to change it. Removing a step also removes steps that depend
on it, after confirmation. Switching to a preset keeps the query in this
tab. Choose **Build a query** to return, or **Start over** to clear it.
Browser Back undoes one change.

### Start from a question

Use the column headings to narrow a preset. **Clear filters** keeps that
question. On a narrow screen, use the **Questions** menu to switch questions,
**Refine** for preset filters and **Hide query** to make room for answers.

| Question | What counts |
| --- | --- |
| Build a query | Active, source-backed Accepted and Unreviewed claims, including literal values |
| Dependencies | A subject pointing to the thing it depends on |
| Decision paths | A decision maker, their decision, its subject and that subject's dependency. Review and origin filters apply to all three steps |
| Shared passages | Distinct claims citing the same revision, character offset and quotation. Filters narrow the claims shown after checking for sharing |
| Earlier revisions | Citations of a note version older than its current revision |

Claims can have several citations. Shared wording alone does not establish
independent corroboration. Check the source and any evidence qualifications.
**Claim and source details** includes identifiers, hashes and available review
history. Navigation links stay separate. Graph filters and Library search
do not change the answers. Display filters grant no access.

### Save or export

**Save & export** saves the question as a SPARQL `.rq` file. Use **Open a saved
question** to rerun it on a new snapshot. The file includes the guided settings
in a comment. Editing the query opens it as text for inspection. A link such as
`#view=questions&ask=shared` also opens a guided question.

Export answers from all pages as a Markdown report, CSV or JSON. The exports
keep one entry per matching citation and preserve the steps of each match.
CSV protects formula-like cells with a leading apostrophe. Use JSON for exact
values. For multi-step questions the viewer shows and exports up to 500
complete matches and flags incomplete results. The builder still considers
all eligible claims when suggesting choices. Narrow the question or run
the saved query with `just query FILE.rq` for the full set.
Keep exports, question files and links private. They can contain identifiers,
values and source text.

### Inspect or edit SPARQL

**SPARQL** shows the SELECT corresponding to the current question. Guided
questions work entirely offline using the verified snapshot. For a custom
SELECT, save a `.rq` file and run `just query FILE.rq` from the checkout against
the intended dataset, or start [`knot serve`](#write-notes-in-the-local-library)
and choose **Run SELECT**. Review files from other people before running them.

The local preview reads the selected dataset's RDF, including named graphs
outside the guided claim list. It runs only on request and displays a separate
table. The preview accepts up to 64 KiB of query text and 64 columns. It stops
after 15 seconds and limits rows to 250 or 2 MiB of results. Use UTF-8 text.
The preview blocks updates, Unicode escape sequences and any occurrence of
`SERVICE`, even in comments or identifiers, to prevent remote queries.
If the dataset has changed, refresh the viewer first.

## Review relationships and entities

Choose **Review** to check an interpretation against its source. Selecting a
pending edge in Graph or opening an unreviewed answer in Questions before
switching takes you to that claim. Graph filters do not restrict the queue.
On narrow screens, use **Browse queue**. The arrows move between items without
recording a decision.

- **Relationships** includes active unreviewed claims with evidence. Search by
  record, relationship, source title or identifier. Follow either linked record
  or choose **Open pinned source** to see the exact revision and passage. Use
  **← Review** or browser Back to restore the selection and reading position.
- **Entities** compares a source name with its proposed identity. Follow the
  declaring note when available and expand **Record identifiers** to distinguish
  similar names. The count refers to explicit imported matches.
  When none are pending, expand a record
  under **Pending relationships by entity** to inspect its claims. A common
  name, declaration or suggested type alone never creates a match.
- **History** opens previous relationship decisions and entity decisions saved
  from the viewer, including the reviewer, time, reason and original evidence.
  Follow the replacement link to review a pending correction.

The exported snapshot and ordinary `knot serve` sessions let you inspect the
queue. To **save** decisions in the selected dataset, start the local owner session
with `knot serve --allow-review` and choose **Review**. The URL grants editing and
review access for this session. Keep it private and stop the server with Ctrl+C.

Choose **Approve**, **Correct** or **Reject**. Check the item in the dialog, give
your name and a reason, then confirm. To change which records a claim connects,
use **Correct** and choose its subject or object. Search the picker by name,
alias or identifier. For an entity match, choose the intended entity instead.
Corrections stay pending until separately approved. A [decision on a claim](reviews.md#review-in-the-viewer)
never decides an identity, and an identity decision never approves claims.

## Write notes in the local Library

```sh
knot serve
knot serve --data-root /path/to/dataset --no-open
```

This starts an owner-local app on `127.0.0.1`, selects a free port and opens Library.
It uses the same installation requirements as the viewer, including Pandoc, and
does not change the selected dataset configuration. The printed URL grants access
to that dataset for this server session: keep it private. Stop the server with
Ctrl+C; restarting gives it a new session URL. `--port` chooses a loopback port;
`--visual-theme` selects a palette. Remote hosting and shared-user access are not
supported. This owner session is separate from scoped MCP grants.

1. Choose **New note**, or select a current ordinary note and choose **Edit note**.
2. Enter a title and body. New notes may optionally name an author and choose
   Markdown or Org. Existing notes retain their author and format.
3. Choose **Preview** to check formatting. Preview does not save anything.
4. Choose **Save note**. The existing note API writes a new immutable revision,
   then the page refreshes its knowledge and selects the saved note.

Optionally open **Connections and themes** before saving. Search existing notes by
title or body, select a target, and explain why it is connected. Author, kind and
an excerpt help distinguish similar titles. Edit explanations or remove links in
the same section; linking never changes the target note. Incoming backlinks appear
automatically after saving. Use **Refresh** before opening the editor to include
notes created elsewhere in its search results.

Select any number of existing themes. Choices refresh when the editor opens.
Older memberships retain their saved labels even when a theme was renamed or
removed from the catalogue; the editor identifies these differences. Remove and
reselect a renamed theme to use its current label. Define new themes through
`knot themes`, then reopen the editor. If choices cannot load, existing memberships
remain intact and **Retry theme choices** reloads the catalogue.

Titles and authors are optional; empty notes are valid. Paragraphs and Unicode
are retained. Unchanged bodies keep their exact bytes, including CRLF line endings;
edited CRLF-only notes retain that convention. Mixed newline styles may normalise
when their text is edited. The saving agent is recorded as `knot-library`; an edit
does not replace original authorship or accept claims.

If another writer saved first, your draft stays in the editor alongside the latest
saved text, connections and themes. Copy any changes you want to keep before
**Discard draft and load latest**, then reconcile them and save against that version.
Cancelling a dirty draft asks for confirmation. Drafts live only in the page and do
not survive a browser crash.

If a response is lost, retry the same save: the draft keeps its identity and the
server recognises identical retries. If the note saved but refreshing failed, the
editor says so and offers **Retry refresh**, which does not save another note.
Use **Refresh** for changes made through the CLI or another window. There is no
background polling; editing opens the current verified version before you write.

Curated notes, imported documents and pinned historical sources are read-only in
this editor. Ordinary notes with entity declarations still require their quoted
evidence to remain valid; edits that invalidate it must use the existing authoring
workflow. The note editor changes titles, bodies, note links and theme memberships.
Review has a separate startup permission. Grant, theme-definition and deletion
actions retain their existing workflows. JSON requests are limited to 1 MiB. Use the
CLI for larger edits. Snapshot rebuilding may take longer for large datasets.

This session can also [save map priorities](#choose-which-names-appear-first)
for the selected dataset. `knot view` and `knot browse` continue to generate
independent read-only files. They carry no editing session or permission to
write back to a dataset.

## Follow a connection on the graph

Squares mark notes and circles mark entities. On the continuous map and in
Live network, each visible name is attached to its point. Select either to
follow the record in place. Its neighbours and their arrows come forward.
Other records fade and stay in position. Hover over a faint record or tab
to its name to read it before you follow it.

### Explore a neighbourhood

- **Select the same record again** to hide the background and fit the
  neighbourhood. Select it again, click empty space or press Escape on the
  map to restore your earlier pan and zoom. Escape closes an open inspection
  first. Clearing the highlight brings back the full map at the current zoom.
- **Shift-click** another record to add or remove it without changing the
  note below the graph. Use Shift+Enter on a name or touch and hold a record
  for the same action. A dashed outline marks each additional selection.
- **Open the highlighted count** in the legend to show just the selected
  records or choose a distance. One hop follows a visible link in either
  direction. Two hops include neighbours of neighbours. The next distance
  appears when it can reveal another record. Follow a neighbour to explore
  from there at the same distance.

The count includes the selected records. Each record counts once, even
when several claims connect the same pair. Hops use the current filters.
Isolating a neighbourhood keeps the live forces running under the same
settings. It leaves the **Connections** list, evidence and Idle unchanged.
Use **Overview** to see the whole filtered map with the record still selected.

If records share a name, look for the second line. In the public example,
**Rainwater trial** can be an **Action** or a **Note · Hypothesis**. When
the types also match, the map uses a saved alias or part of the record ID.
These hints stay the same when you zoom or filter the map.

Select a note's square or name to read the full current note below the graph.
Scroll to continue reading. Hovering over another point or focusing its name
shows a separate preview and keeps the selected note in place. **Read in Library**
opens reading options, exact source and revision history.

Select an entity's circle or name to see an **Associated note** when one is
available under the current graph filters. If you followed a note to the entity,
that note appears first. Use the arrows beside the note title to read the others
without moving the graph. The title opens that note in Library. Only saved
associations count. Inspect the relationship itself to check its evidence.

The trail above the title lets you revisit recent steps. You can also choose
a record in search or use **Explore connections** in Library.

Roll the wheel over an area or pinch to zoom. Points stay in the same locations
relative to each other. As space opens up, names, arrows and relationship verbs
appear automatically. On dense maps the faint background shows where many
connections overlap. Use individual arrows or the connection list to check
which records are related. Proximity alone carries no evidence.
Drag the background to pan. **Overview** or Home fits the whole network while
keeping your selection and filters. Use **Back** or browser Back to retrace
your steps. Forward restores the later camera. Existing `#view=graph&id=…`,
`#view=graph&map=all` and region links open on this same map.

Solid arrows represent claims and dashed arrows represent saved navigation.
Read the arrow from its starting point towards the arrowhead. Hover over an
arrow or focus its verb to highlight both endpoints and preview the direction,
review state, origin and available quotation and rationale. Select it for the
inspection below the map.
**Open pinned source** opens the cited revision. Use browser Back to return to
the inspection. Escape closes it. Two arrows can cite the same passage and
carry different review decisions. Repetition does not establish corroboration.

### Relationship wording

An optional caption can describe a specific arrow, such as “records a request for”.
When a claim uses a caption, its inspector also shows the RDF predicate. The
review status applies to the source-backed claim. Captions are editorial aids
and do not affect identity, retrieval, evidence or review state.

The viewer reads `http://purl.org/dc/terms/title` in the
`urn:knot:relationship-descriptions` named graph. Supply one printable literal
of up to 120 characters on the assertion IRI or on the saved note link IRI.
For an entity association, put the title on an `rdf:Statement` describing the
revision's `urn:knot:vocab:associatedEntity` triple. The subject is the immutable
revision IRI and the object is the displayed entity IRI.

The viewer starts from existing arrows. A caption cannot introduce a link.
Saving a new revision leaves the previous revision's captions behind. Review
the new navigation and supply fresh wording where useful. If a caption is
absent, ambiguous or invalid, the viewer uses the usual relationship wording.

`just quality` counts current note links and associations and how many have a
usable caption. The editorial warning `note_caption_lapsed` identifies a target
whose caption is missing or unusable after an edit, if an earlier revision's
caption is still available. The check compares destinations, even when links
move. New relationships and notes that never used captions need no wording.
The check never copies previous wording or changes the saved note.

### Keyboard and selection

Tab through names and verbs. Enter follows a name or inspects a relationship.
With the map focused, use the arrow keys to pan and + or − to zoom. The system
reduced-motion preference makes camera and disclosure changes immediate.
**Connections** jumps to the selected record's paged list, including relationships
that cannot fit on the map. **Overview** also offers **Browse all connections**.
Each connection retains its direction and individual evidence.

The map uses a local Web Worker to compute positions and WebGL to draw points
and lines. The viewer includes both in the offline file. If the browser blocks
workers, the layout runs on the page. If WebGL is unavailable or its context
is lost, the map uses Canvas 2D. Large maps may respond more slowly in these
cases. Direct links to Library open without starting the map.

### Filters

**Filters** offers review status, origin, knowledge kind, theme and node type.
Active filters appear in the closed summary. **Clear filters** restores hidden
connections. An isolated record has no saved connections. A separate message
indicates when filters hide a record's connections.

Uncheck **Associated notes** to hide saved note navigation and associated or
standalone notes. Notes participating in visible claims or literal attributes
remain subject to the claim filters. **Accepted only** suppresses note navigation
and disables its toggle. The selected root stays visible. Library still searches
and displays the included records and their evidence. Display filters grant no
access and remove no data from the exported file.

### Choose which names appear first

Open **Graph → Layout & motion → Cluster guides** to try automatic priorities
on the continuous map or in Live network. On narrow screens open **Layout**.
Hover over a point or tab to a name to see why it has priority. Zoom in one
step to look for records linking groups, then inspect the arrows for evidence.

| Weight | When the name gets priority | Good candidates |
| --- | --- | --- |
| **Landmark** | From Overview onwards | A project overview, a central topic or the starting question for an investigation |
| **Important** | From the first zoom step inwards | A linking note, a decision or a key source you want to find inside a cluster |
| **Normal** | Ordinary placement, even if Cluster guides would promote it | A frequently linked reference that needs no special emphasis |

Cluster guides gives one **Landmark** to each group with a qualifying hub.
It picks the record with the most distinct neighbours inside that group,
with a minimum of three. A record linked both within and outside its group
gets **Important**. A hub that also links groups keeps **Landmark**. The
groups come from the same connections that guide Live network. Filters can
change these suggestions. Parallel and reciprocal links count once.

To set your own weight, run `knot serve`, select a note or entity on the map,
then open **Connections → Map priority**. Choose a level and **Save priority**.
Your choice overrides the suggestion. Choose **Default** and save to remove
the override. Even an isolated note can be a Landmark.

In this owner session the Cluster guides switch saves immediately. Both settings
belong to the [selected dataset](datasets.md#map-priorities) and travel with
new exports. If someone changes the same setting, use **Refresh** to see their
choice before saving again. In a read-only export the switch lasts until reload.
Existing datasets start with guides off and no overrides.

The map always gives first choice of space to the selection and the records
you are zooming towards or pointing at. Names still need room to fit. Weights
affect only which labels get that room. They leave positions, physics, filters,
search, evidence, review status, Branch layout and Idle unchanged.

### Optional layouts

**Layout & motion** offers two additional ways to arrange records. On narrow
screens the disclosure is called **Layout**.

- **Branch layout** starts with up to ten neighbours. **Show more neighbours**,
  **+ Hop**, **Include**, **Expand** and **Collapse** adjust the branch. **Focus**
  makes a listed neighbour the root. **Cross-links** shows extra connections
  between visible neighbours. Select a record to emphasise its drawn connections.
  Click empty space to return to the root without collapsing the branch.
  The drawing is capped at 100 records and 300
  connections. **Reset branches** keeps your filters and spacing.
  **Live layout** starts motion and **Pause layout** freezes it. **Fit**
  frames the branch.
- **Live network** starts with every eligible record in view. Over the first
  few seconds, closely linked groups move apart to make room for each other.
  Larger groups get more space. You can zoom or inspect a connection while
  the records are moving. Drag a point or name to move it and watch its
  neighbours respond. Drag the background to pan.
  Zoom with the wheel, pinch or + and − to reveal names, arrows and verbs.
  **Overview** or Home fits the moving network. Choose **Continuous map** to
  return to the fixed layout at your previous zoom. Reopening a settled
  network restores its positions.

In Live network, **Pause** beside the zoom controls freezes the arrangement.
You can still move individual records, follow names and inspect sources.
**Resume** enables the forces again. Movement settles on its own. Dragging a
record or changing **Node spacing** wakes the layout. Spacing also works when
paused. Branch and Live network keep separate positions and motion settings.
The simulation stops when you switch to Library, Questions or Idle, or hide the tab.
Branch starts paused, as does Live network with reduced motion.

Live network asks for confirmation above 100 records. The viewer runs the
forces in an offline Web Worker and draws the moving points and lines with
WebGL. The same fallbacks as the continuous map apply. All eligible links
affect the layout. Above 1,400 connections the drawing samples background
lines, giving priority to the selected record and nearby detail. Use
**Connections** or **Browse all connections** for the complete lists.
Groups guide the layout and optional label priorities. To check what connects two records,
inspect the arrow and its evidence. The underlying data remains a snapshot.

## Idle Mode

Choose **Idle**, then **Start**, for a cinematic tour of the current snapshot.
The nearly black canvas uses fine emerald connections and softly glowing nodes.
It starts from your selection when eligible, otherwise chooses a suitable starting
point. It needs no AI service or internet connection and never changes knowledge.

A node brightens and remains the focus for **3 seconds**. Its existing curated or
authored excerpt then fades into a reading panel for **15 seconds** by default, with attribution
and qualifications. After the panel fades away, the camera follows a real connecting
edge over **4 seconds**. Neighbours around the destination gradually appear while
old peripheral nodes fade. Fades are additional to the reading and travel periods.
Nodes without suitable text skip the reading stage and remain part of the journey.

The tour follows saved links, declared associations and eligible claims in either
direction, preserving original arrows and review/origin labels. At a fork it chooses
one branch. It continues until the path ends or would revisit a node in that chain,
then fades into another starting point without drawing a fictional connection.
There is no fixed step limit. Small collections pause longer before repeating;
a singleton completes its focus/reading sequence and then stays still.

Positions persist throughout the Idle session, including revisits. The camera moves
at a fixed zoom without force simulations or fitting the whole graph. A settled
neighbourhood contains at most 20 records/40 connections; the union during travel
contains at most 40/80. Omission counts describe capped context. Some geography can
remain offscreen, and long labels or dense cross-links can still overlap.

- **Start / Pause / Resume:** control the tour explicitly. Pause freezes the current
  camera position and fades; Resume continues from that point. Mouse movement does
  not stop it. Space also toggles playback outside interactive controls.
- **Depth:** choose one hop (default) or two.
- **Read** sets the reading time for the next excerpt. Choose 10, 15, 20, 30, 60 or 120 seconds.
- **Exploration filters:** start with your Graph filters. Changes here affect only
  Idle and restart its focus sequence. Accepted-only hides authored navigation; it
  does not mark source notes as accepted claims.
- **Pause and read source:** available in the knowledge panel, opens the exact
  displayed revision in Library. Focusing the panel also pauses the tour.
- **Open another window:** open the same snapshot with the current Idle filters and
  press Start there. Move it to your second monitor, then choose **Full screen**.
  A browser may open a detachable tab. Each window loads its own copy of the snapshot.
- **Exit Idle:** restore the previous selection, reading revision, filters, layout,
  scroll and navigation context. Browser Back does the same; Forward opens Idle ready.
  Escape leaves full screen first, then exits Idle outside full screen.

A visible window keeps exploring while you work elsewhere. Hidden/minimised windows
freeze the sequence and resume its remaining time if you left it running. Reduced
motion retains focus and reading but replaces travel and fades with discrete updates.
Automatic visits do not add history, Library recents or dataset records. Full-screen
denial leaves the ordinary window usable; keeping the operating system awake is
outside this feature. Coordinates are released on Exit; a new session can have a
different geography.

Idle uses the loaded snapshot until you regenerate and reload it. Full screen and
filters do not redact embedded knowledge or add access controls. Run `knot view`
again after updating the application to generate a page with the current Idle controls.

## Snapshot freshness and troubleshooting

Regenerate and reload after changing knowledge. The displayed timestamp identifies
the snapshot; it cannot detect later edits. Export checks input signatures before
and after reading and atomically replaces the HTML only when verification succeeds.
This is an owner-local export containing all included data. Browser filters are not
access controls, and this command does not implement an MCP-scoped export.

The [example collection](../data-examples/README.md) supplies the shared demo/test
inputs. Generate it in an empty directory without changing your selected dataset:

```sh
just example-data /tmp/knot-example-data
knot browse --data-root /tmp/knot-example-data --output /tmp/knot-example.html --open
```

| Symptom | Check |
| --- | --- |
| New note or correction is missing | Rerun `knot view`, check the printed dataset/output path and select the record. An already open snapshot does not refresh itself. Use `--no-open` and reload if you want to reuse a tab. |
| A note is readable in Library but absent from the graph | Check Filters and Associated notes. Zoom towards the points for names or open Connections for the full list. |
| Browser reports `ERR_FILE_NOT_FOUND` | Open the exact path printed by the latest export. Regenerate if the file or temporary example directory was removed; use `--output` for a stable location. |
| Export succeeds but browser launch fails | Open the printed HTML path manually. WSL uses `wslpath` and Windows PowerShell when available; a Windows browser needs the Windows/WSL path rather than a Linux-only file URL. |
| Pandoc or PyVis is missing | Install Pandoc separately and the `visualisation`/`dev` extra in KNOT's Python environment. The legacy literal-text viewer needs PyVis but does not require Pandoc. |

Run `knot view --help` or `knot view --legacy --help` for the respective options.

## Visual themes

Choose a theme and regenerate the viewer:

```sh
knot theme list
knot theme use midnight
knot theme show
knot view --open
```

Use `./knot` from an uninstalled source checkout. Three palettes are included:

| Name | Appearance |
| --- | --- |
| `matrix` | Green terminal colours; the initial default |
| `paper` | Light background with blue accents |
| `midnight` | Dark navy background with blue and teal accents |

`knot theme use` saves the choice in user configuration. `knot browse`, `knot view`, `just visualise`
and the Python viewer command use it for subsequent exports. It can be chosen
before setting up a dataset and remains selected when switching datasets. Existing
HTML files stay as exported; run `knot view --open` to generate an updated snapshot.

For one export, use `knot view --visual-theme paper` or pass a CSS/JSON path. This
overrides the saved preference without changing it. `--theme concepts` on
`knot view --legacy` filters knowledge by topic and can be combined with any visual
theme. In the current interface, use Library theme groups or Graph's theme filter
after exporting.

### Make or drop in a CSS theme

```sh
knot theme create ocean --from midnight
# Edit the CSS file at the reported path.
knot theme use ocean
knot view --open
```

`create` copies the complete palette, ready to edit. It never overwrites an existing
theme or selects it automatically. Drop your own `ocean.css` into the user theme
folder to make it available by name without changing application code. A minimal
example is:

```css
:root {
  color-scheme: dark;
  --accent: #60c7ff;
  --background: #061520;
  --text: #d8edfa;
  --entity: #247a99;
  --accepted: #60c7ff;
  --font-ui: system-ui, sans-serif;
  --font-graph: sans-serif;
}
```

The folder is normally `~/.config/knot/themes/`, or `$XDG_CONFIG_HOME/knot/themes/`.
With `KNOT_CONFIG`, it is the `themes/` folder beside that configuration file.
`knot theme list` reports its absolute path and the available names. Use lowercase
slug filenames. Bundled names are reserved; select an explicit file path to use a
custom file with the same name. If a custom name has both `.css` and `.json` files,
CSS takes precedence.

CSS palettes contain one `:root` block of the supported variables and optional
`color-scheme`. Comments are allowed. KNOT reads those values for both CSS and the
canvas graph; arbitrary selectors, imports and CSS expressions are not supported.
Use `create` to see all available variables, or inspect the complete
[Midnight palette](../src/knot/presentation/themes/midnight.css). Values omitted
from a custom file inherit Matrix defaults; copy a complete palette when changing
between light and dark backgrounds.

### JSON palettes

Existing JSON palettes remain supported in the same folder or by explicit path:

```json
{
  "schema_version": 1,
  "name": "Ocean",
  "colors": {
    "accent": "#60c7ff",
    "background": "#061520",
    "text": "#d8edfa",
    "entity": "#247a99",
    "accepted": "#60c7ff"
  },
  "fonts": {"ui": "system-ui, sans-serif", "graph": "sans-serif"}
}
```

For a complete light theme, copy
[Paper](../src/knot/presentation/themes/paper.json) and edit its values. The
[Matrix definition](../src/knot/presentation/themes/matrix.json) lists every supported
colour token and the `ui`, `body` and `graph` font roles. `color_scheme` accepts
`dark` or `light`. Colours use hexadecimal RGB/RGBA values; fonts name locally
available families. Unknown fields, invalid colours and unsupported versions fail
before an existing export is overwritten. CSS palettes use `--font-ui`, `--font-body`
and `--font-graph` for the three font roles. Invalid theme selections leave the
saved preference unchanged. A missing selected file produces an error; select
`matrix` again or use an explicit export override to recover.

Keep personal theme files outside the application checkout. They may live in the
data repository if you want to share them with that dataset. Export embeds the
resolved palette, so recipients need neither the theme file nor internet access.
Contributed bundled themes live under `src/knot/presentation/themes/`; adding a
valid CSS or JSON file with a lowercase slug filename makes it selectable by name.

Colours and fonts apply to both the page and the canvas. Shapes, claim status,
inference dashes, note links, evidence and filtering retain their meanings. Choose
readable contrast and distinct status colours; the loader validates syntax, not
accessibility. The default Matrix colours are described below.

## Existing full-network viewer

Use `--legacy` for the previous full-network viewer and its export-time filters:

```sh
knot view --legacy                         # Unified graph with overlapping theme hubs
knot view --legacy --focus "Example project"
just visualise-theme systems-and-flow
just visualise-frameworks          # Competencies, mastery criteria and requirements
just visualise-frameworks Mentoring
```

These commands open the default browser, including the Windows browser when running
in WSL. Outputs default to `views/graph.html` or `views/frameworks.html` under the
selected dataset. They open the legacy graph-only page; the **Live network** button
in the current interface is a different presentation of the shared Graph/Library data.
To export without opening a browser:

```sh
knot view --legacy --frameworks --output /tmp/frameworks.html --no-open
# Direct module invocation is also export-only by default:
PYTHONPATH=src .venv/bin/python -m knot.presentation.visualise
```

Legacy exports require at least one matching note or claim. `--frameworks` needs
imported framework claims; a note-only dataset has none. Topic examples also need
matching memberships. If filtering finds nothing, export stops with an explicit
error rather than generating an empty graph.

The controls and visual roles below apply to this legacy page. For the current
interface, use [Library reading](#read-in-library) and
[continuous graph exploration](#follow-a-connection-on-the-graph) above.

### Read and explore the graph

Notes and entities share the graph. Free writing without claim relationships
appears as blue boxes; notes used in claims appear as purple ovals. Blue **links to**
edges connect notes and retain your explanation;
blue **about** edges show saved note–entity associations. These connections do not
imply agreement, causation or claim acceptance. You do not need to create an entity
just to put a note on the graph. Regenerate the snapshot after saving links.

Use the sidebar to toggle individual notes, entities, node types and themes immediately.
Search narrows the checkbox list by title, preferred name, historical alias, type or ID.
All search words must occur, in any order (for example, `example project`
finds **Example project notes**). **Show matches** enables
those entities; **Hide non-matches** enables the matches and hides all other entities.
Other filters still apply, and visible claims require both endpoints. Clear the search
and click **Show matches** to restore all entities. Selecting an entity's name or graph
node opens its notes and visible connections; **Focus on this entity/note** shows
its immediate connections, including incoming links. **Entity details** exposes the stable identifier and
historical names. Names remain complete on the canvas and in the inspector.
While focused, **+1 hop** adds the next layer of relationships around every visible
note and entity. Repeat to keep exploring; the focus label shows the current depth.
**−1 hop** removes one outer layer, stopping at direct connections (one hop).
**Reset hops** returns straight to direct connections, and **Clear focus** restores the wider
view. Expansion respects active filters and hidden nodes, follows relationships in
both directions, and does not traverse theme hubs or literal attributes. The button
disables when there are no more matching connections in the exported snapshot.
Selections within a filter group match any selected value; different groups combine.
Theme filters match each claim's memberships, with **No assigned theme** available.

**Associated notes** appear above the connections, with the first note open for reading.
Expand other note titles to compare ideas, and **Sources & qualifications** to inspect
the original quotations, source locations and pinned revisions. Authorship identifies
who wrote the text. Only current notes explicitly associated with that
entity appear; selecting a note also displays its own body. Matching names do not establish an association. An entity without one
shows an empty message. Claim filters affect the connections, not these contextual
notes, and displaying a note does not accept any claim.

The Claims section filters review status and Explicit/Inferred origin for claims.
Knowledge kind and theme filters also apply to notes and their links. Purple ovals
represent notes that participate in claim relationships; blue boxes represent other
associated or standalone notes. These are visual roles, not new stored note types.
A note used in both roles appears once as a purple oval. **Associated notes** toggles
note navigation and standalone notes; claim endpoints remain visible according to
the claim filters. Green circles represent subjects or source documents. Evidence
stays in the inspector as exact quotations, with no evidence nodes on the graph.
Accepted-only views hide standalone notes and note navigation, which has no claim
review status. Click a blue link to read its explanation and move to either endpoint.
Literal values appear as **attributes** of their subject, with separate counts, rather
than independent nodes. Select an attribute to read its exact value, datatype, language
where recorded, original quotations and review details. The same claim filters apply
to attributes; a subject with only attributes remains visible when those values match.
Click a connection or graph edge to keep its exact quotations, source paths, rationale
and review details under **Evidence cited by this claim**. Bright green edges are accepted;
muted green edges are unreviewed; dashed edges are inferred. Use
`--accepted-only` with the Python command to show accepted assertions only.
Diamond nodes and faint dotted links show separately reviewed theme membership, excluded
from the claim count and hidden when only Accepted claims are selected. **Theme hubs**
toggles their display independently of the theme filters. `--no-themes` omits these
theme links from the export. `--theme <slug>` and `--kind <kind>` select narrower exports.
Filtered note exports retain immediate linked context, including incoming links.
`--frameworks` exports framework claims only.
At overview zoom, theme links become faint solid lines for smoother rendering; zooming
closer restores their dots. Inferred claim edges keep their dashes at every zoom level.
Framework definitions and other text values are inspectable attributes. Their RDF
values are displayed separately from exact source quotations, since a source-backed
definition can be an interpretation. The viewer omits literal paragraphs as nodes.

Drag nodes and scroll to zoom. Layout pauses after the initial arrangement; filters
preserve positions by default. **Spacing** adjusts separation from 1× to 4×, starting
at a roomier 1.5×. Changing it animates the visible layout without changing your zoom.
With Live layout off, **Rearrange** runs a short animation and pauses after settling
or four seconds.
Enable **Live layout** to keep the layout responsive to dragging, spacing and filters;
it can settle naturally but stays enabled. **Pause layout** freezes it and switches
Live layout off. **Fit view** frames the current graph. Resetting filters preserves
your spacing and live-layout preference. Edge labels can be hidden to reduce clutter. Counts show
visible versus exported entities/claims, and **Reset all filters** restores the exported
snapshot. It cannot restore claims excluded by command-line filters.

The views embed their assets and require no server or internet
connection. Filtering changes visibility only; the HTML still contains all exported
evidence. Regenerate it to see newly saved notes or review decisions. Generated HTML
is ignored by Git. [ADR 0026](../design_decisions/0026-live-offline-graph-filters.md) records
the filter and evidence semantics.

Use `just quality` to check citations and receive naming/granularity warnings after
authoring. [ADR 0028](../design_decisions/0028-meaningful-entity-names-and-value-presentation.md)
defines naming and value-presentation conventions.
