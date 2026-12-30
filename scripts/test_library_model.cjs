const { test } = require('node:test');
const assert = require('node:assert/strict');
const { create, route, hash } = require('../src/knot/presentation/library_model.js');
const Navigation = require('../src/knot/presentation/library_navigation.js');
const Review = require('../src/knot/presentation/library_review_model.js');
const Directory = require('../src/knot/presentation/library_directory.js');
const { create: layout, scalePositions } = require('../src/knot/presentation/library_layout.js');

/** @returns {LibrarySnapshot} */
function example() {
  /** @type {Record<string,LibraryNote>} */
  const notes = {
    n: {
      id: 'n',
      revision: 'first',
      format: 'markdown',
      sources: [],
      title: 'Same label',
      body: 'body',
      kind: null,
      entities: [],
      history: [],
      navigation: {
        themes: [
          { id: 'x', label: 'X' },
          { id: 'y', label: 'Y' },
        ],
        links: [],
        declarations: [],
      },
    },
    isolated: {
      id: 'isolated',
      revision: 'only',
      format: 'markdown',
      sources: [],
      body: 'empty',
      history: [],
      title: 'Isolated',
      navigation: { themes: [], links: [], declarations: [] },
      entities: [],
    },
  };
  const entities = Object.fromEntries(
    ['a', 'b', 'c', 'd'].map(
      /** @returns {[string,LibraryEntity]} */ (id) => [
        id,
        { id, title: 'Same label', types: ['Project'], aliases: [], typing: [], themes: [] },
      ],
    ),
  );
  const claims = Object.fromEntries(
    [
      ['ab', 'a', 'b'],
      ['ac', 'a', 'c'],
      ['bd', 'b', 'd'],
      ['cd', 'c', 'd'],
    ].map(
      /** @returns {[string,LibraryClaim]} */ ([id, from, to]) => [
        id,
        {
          id,
          subject: { id: from, label: from },
          object: { id: to, label: to },
          status: 'Unreviewed',
          origin: 'Explicit',
          predicate: 'relatedTo',
          lifecycle: 'Active',
          rationale: 'Synthetic relationship',
          evidence: [],
          kind: 'Idea',
          themes: [],
        },
      ],
    ),
  );

  /** @type {LibraryRelation[]} */
  const relations = Object.values(claims).map(
    /** @returns {LibraryRelation} */ (c) => ({
      id: c.id,
      from: c.subject.id,
      to: c.object.id,
      kind: 'claim',
      label: 'relatedTo',
      status: c.status,
      origin: c.origin,
      themes: [],
      knowledge_kind: 'Idea',
    }),
  );
  relations.push({ id: 'link', from: 'n', to: 'a', kind: 'association', label: 'about' });
  return {
    manifest: { generated_at: '', fingerprint: '', boundary: '', history: '', counts: {} },
    sources: {},
    reviews: [],
    historical_claims: {},
    themes: [],
    palette: { colors: {}, fonts: {} },

    notes,
    entities,
    claims,
    relations,
    bodies: { empty: { text: '', html: {} }, body: { text: 'A body-only needle', html: {} } },
  };
}
test('Only pending, active, cited relationships enter review, independent of the Graph filters', () => {
  const model = example();
  const pin = { id: 'citation', revision: 'first', quote: 'Garden note' };
  model.claims.ab.evidence = [pin];
  model.claims.ac.evidence = [pin];
  model.claims.ac.status = 'Accepted';
  model.claims.bd.evidence = [pin];
  model.claims.bd.lifecycle = 'Superseded';
  model.entities.a.aliases = ['Other name'];
  const index = create(model);
  index.eligible({ status: 'Accepted' });
  const queues = Review.queues(index);
  assert.deepEqual(
    queues.claims.map((item) => item.id),
    ['ab'],
  );
  assert.deepEqual(queues.identities, [], 'Matching names alone never propose identity');
  assert.equal(Review.filtered(queues.claims, 'OTHER relatedTo name')[0].id, 'ab');
  assert.deepEqual(
    Review.byEntity(index, queues.claims).map((group) => group.record.id),
    ['a', 'b'],
  );
  assert.equal(
    Review.initial(queues.claims, { view: 'review', review: { queue: 'claims', target: 'ac' } }),
    undefined,
    'An unavailable deep link must never substitute a different pending item',
  );
});

test('A failed refresh or an uncertain write can only retry the read', () => {
  assert.equal(Review.requiresRefresh(true, 400), true, 'saved decision, refresh failed');
  assert.equal(Review.requiresRefresh(false, 409), true, 'stale snapshot');
  assert.equal(Review.requiresRefresh(false, undefined), true, 'lost response');
  assert.equal(Review.requiresRefresh(false, 500), true, 'unknown write outcome');
  assert.equal(Review.requiresRefresh(false, 400), false, 'editable validation error');
});

test('An approval advances only its own queue and snapshot, preserving evidence and parallel edges', () => {
  const model = example();
  const claim = model.claims.ab;
  claim.evidence = [{ id: 'pin', revision: 'first', quote: 'A garden record' }];
  const other = { ...claim, id: 'other' };
  model.claims.other = other;
  model.relations.push({ ...model.relations[0], id: other.id });
  /** @type {ReviewSubmission} */
  const sent = {
    target: claim.id,
    expected: model.manifest.fingerprint,
    kind: 'claim',
    action: 'accept',
    reviewer: 'Test reviewer',
    reason: 'Verified the quotation.',
  };
  /** @type {ReviewReceipt} */
  const receipt = {
    id: 'event',
    action: 'accept',
    approval: {
      manifest: { ...model.manifest, fingerprint: 'new' },
      event: { ...sent, id: 'event', time: '2026-01-01T00:00:00Z' },
      historical: {
        ...claim,
        subject: 'a',
        object: 'b',
        subject_label: 'A',
        object_label: 'B',
        status: 'urn:knot:vocab:Accepted',
      },
    },
  };
  const next = Review.afterApproval(model, sent, receipt);
  assert.equal(next.manifest.fingerprint, 'new');
  assert.equal(next.claims.ab.status, 'Accepted');
  assert.equal(next.claims.ab.evidence, claim.evidence);
  assert.equal(next.historical_claims.ab, receipt.approval.historical);
  assert.equal(next.bodies, model.bodies);
  assert.equal(model.claims.ab.status, 'Unreviewed');
  assert.deepEqual(model.reviews, []);
  const index = create(next);
  const pending = Review.queues(index);
  assert.deepEqual(
    pending.claims.map((item) => item.id),
    ['other'],
  );
  assert.equal(pending.history[0].event, receipt.approval.event);
  assert.deepEqual(
    index
      .eligible({ status: 'Accepted' })
      .connections.filter((edge) => !edge.navigation)
      .map((edge) => edge.id),
    ['ab'],
  );
  assert.equal(Review.afterApproval(next, sent, receipt), undefined);
  assert.equal(Review.afterApproval(model, { ...sent, target: other.id }, receipt), undefined);
  assert.equal(Review.afterApproval(model, { ...sent, kind: 'identity' }, receipt), undefined);
  assert.equal(Review.afterApproval(model, sent, { id: 'event', action: 'accept' }), undefined);
});

test('Review retains the exact pending item across navigation without putting a draft in the hash', () => {
  const manual = {
    view: 'review',
    id: 'record',
    revision: 'version',
    review: { queue: 'identities', target: 'urn:proposal:a+b&c' },
  };
  assert.deepEqual(route(hash(manual)), manual);
  const entered = Navigation.transition(manual, { view: 'idle' });
  const returned = Navigation.transition(
    entered.selection,
    { view: 'review', revision: manual.revision },
    manual,
  );
  assert.deepEqual(returned.selection, manual);
  assert.deepEqual(Navigation.transition(manual, { view: 'graph', id: 'record' }).selection, {
    view: 'graph',
    id: 'record',
    revision: null,
  });
});

test('Entity review references only the matching revision and deduplicates shared citations', () => {
  const model = example();
  const pin = { id: 'first', revision: 'one', quote: 'The group met.' };
  model.claims.ab.evidence = [pin, { id: 'other', revision: 'two', quote: 'Unrelated context.' }];
  model.claims.ac.evidence = [pin];
  const match = {
    id: 'proposal',
    source: 'a',
    label: 'Group',
    entity: 'd',
    rationale: 'Compare names.',
    revision: 'one',
    claims: ['ab', 'ac'],
  };
  model.identity_proposals = { proposal: match };
  const queues = Review.queues(create(model));
  assert.deepEqual(
    queues.identities.map((item) => item.id),
    ['proposal'],
  );
  assert.deepEqual(Review.mentions(model, match), [pin]);
  assert.equal(Review.initial(queues.claims, { view: 'review', id: 'c' }).id, 'ac');
});

test('An unfiled note and overlapping theme folders share the original records', () => {
  const index = create(example());
  const manualRoute = { view: 'library', id: 'note', revision: 'old-revision' };
  const folders = index.noteFolders();
  assert.deepEqual(
    [...folders.get('unfiled').groups.get('Unspecified')].map((n) => n.id),
    ['isolated'],
  );
  for (const folder of ['theme:x', 'theme:y']) {
    assert.equal(folders.get(folder).groups.get('Unspecified')[0], index.byId.get('n'));
    /** @type {LibraryRoute} */
    const path = { view: 'library', id: 'n', revision: null, folder, group: 'Unspecified' };
    assert.deepEqual(route(hash(path)), path);
    assert.deepEqual(Navigation.transition(manualRoute, path).selection, path);
  }
});

test('Subject identifiers keep namesakes separate across folders', () => {
  const model = example();
  const { notes } = model;
  const filing = create({
    ...model,
    notes: {
      ...notes,
      n: { ...notes.n, entities: ['a', 'b'], kind: 'Idea' },
      subjectOnly: { ...notes.isolated, id: 'subjectOnly', entities: ['a'] },
      kindOnly: { ...notes.isolated, id: 'kindOnly', kind: 'Idea' },
    },
  });
  const filed = filing.noteFolders();
  assert.equal(filed.get('unfiled').count, 1);
  assert.deepEqual(
    filed
      .get('unfiled')
      .groups.get('Unspecified')
      .map((n) => n.id),
    ['isolated'],
  );
  assert.equal(filed.get('kinds').count, 2);
  assert.deepEqual(
    new Set(filed.get('kinds').groups.get('Idea')),
    new Set([filing.byId.get('n'), filing.byId.get('kindOnly')]),
  );
  assert.equal(filed.get('theme:x').groups.get('Idea')[0], filing.byId.get('n'));
  const subjects = filed.get('subjects');
  assert.equal(subjects.count, 2);
  assert.deepEqual(
    [...subjects.groups.keys()],
    ['a', 'b'],
    'Subjects with matching labels have separate folders',
  );
});

test('Explicit routes and pinned revisions override the default selection', () => {
  assert.equal(route('', 'a').id, 'a', 'A demo can open on a connected record');
  assert.equal(route('#view=library', 'a').id, null, 'Explicit routes override the demo start');
  assert.equal(route(hash({ view: 'graph', id: 'n' }), 'a').id, 'n');
  const target = {
    view: 'library',
    id: 'urn:knot:note:one',
    revision: 'urn:knot:note-revision:old',
  };
  assert.deepEqual(route(hash(target)), target);
});

test('The tree resolves overlapping paths without choosing a subject for a direct link', () => {
  const model = example();
  model.notes.n.entities = ['a', 'b'];
  const index = create(model);
  const directory = Directory.create(index);
  const root = { view: 'library' };
  assert.deepEqual(
    directory.roots.map(({ title }) => title),
    ['All notes', 'Subjects', 'Unfiled', 'X', 'Y'],
  );
  assert.deepEqual(
    directory.children(root).map(({ note }) => note.id),
    ['isolated', 'n'],
  );
  const direct = { ...root, id: 'n' };
  const namesakes = directory.children({ ...root, folder: 'subjects' });
  assert.equal(namesakes.length, 2);
  assert.notEqual(namesakes[0].qualifier, namesakes[1].qualifier);
  assert.deepEqual(
    directory.path(direct).map(({ route }) => route),
    [root, direct],
  );
  for (const folder of ['theme:x', 'theme:y']) {
    const parent = { ...root, folder };
    const [leaf] = directory.children(parent);
    assert.equal(leaf.note, index.byId.get('n'));
    assert.deepEqual(
      directory.path(route(hash(leaf.route))).map((entry) => entry.route),
      [parent, leaf.route],
    );
    assert.equal(leaf.also.length, 1);
    assert.notEqual('theme:' + leaf.also[0].id, folder);
    const legacy = { ...parent, group: 'Unspecified' };
    assert.equal(directory.children(legacy)[0].note, leaf.note);
    assert.equal(directory.path(legacy).at(-1).title, 'Unspecified');
    assert.deepEqual(directory.path({ ...legacy, id: 'n' }), directory.path(leaf.route));
  }
  for (const group of namesakes) {
    const leaf = directory.children(group.route)[0];
    assert.equal(leaf.note, index.byId.get('n'));
    assert.deepEqual(
      directory.path(route(hash(leaf.route))).map((entry) => entry.route),
      [{ ...root, folder: 'subjects' }, group.route, leaf.route],
    );
  }
  for (const id of ['a', 'b']) {
    const item = directory.path({ ...root, id }).at(-1);
    assert.equal(item.route.group, id, 'Even namesakes resolve to their own subject branch');
  }
});

test('Nested theme paths survive renaming or moving a note without leaking across themes', () => {
  const model = example();
  const makeNote = (/** @type {string} */ id) => ({
    ...model.notes.n,
    id,
    title: id,
    navigation: { ...model.notes.n.navigation, themes: [{ id: 'x', label: 'X' }] },
  });
  for (const id of ['open', 'soil', 'rain']) model.notes[id] = makeNote(id);
  model.theme_folders = {
    x: [
      {
        id: 'folder:land',
        title: 'Land',
        notes: ['soil'],
        folders: [{ id: 'folder:water', title: 'Water', notes: ['n', 'isolated'], folders: [] }],
      },
      { id: 'subject:a', title: 'Rain', notes: ['rain'], folders: [] },
    ],
  };
  const index = create(model);
  const directory = Directory.create(index);
  const theme = { view: 'library', folder: 'theme:x' };
  const [land, rain, open] = directory.children(theme);
  assert.deepEqual([land.count, rain.count, open.note.id], [2, 1, 'open']);
  const [water, soil] = directory.children(land.route);
  assert.equal(soil.note, index.byId.get('soil'));
  assert.equal(water.count, 1);
  const [entry] = directory.children(water.route);
  const deep = route(hash(entry.route));
  assert.equal(deep.group, 'folder:water');
  const path = directory.path(deep);
  assert.deepEqual(
    path.map((e) => e.title),
    ['X', 'Land', 'Water', 'Same label'],
  );
  assert.equal(path[1], land);
  assert.equal(path[2], water);
  assert.equal(path[3], entry);
  assert.deepEqual(directory.path({ ...theme, group: 'missing' }), []);
  assert.equal(directory.path({ ...deep, folder: 'theme:y' }).length, 2);
  assert.equal(directory.path({ ...deep, id: 'isolated' })[0].title, 'All notes');
  model.theme_folders.x[0].folders[0].title = 'Irrigation';
  assert.equal(Directory.create(create(model)).path(deep)[2].title, 'Irrigation');
  model.theme_folders = {};
  const flat = Directory.create(create(model));
  assert.deepEqual(
    flat.path(deep).map((e) => e.title),
    ['X', 'Same label'],
  );
  assert.deepEqual(flat.path(water.route), []);
  assert.deepEqual(
    flat.children(theme).map((e) => e.note.id),
    ['open', 'rain', 'soil', 'n'],
  );
});

test('A missing folder, stale membership or unknown record cannot substitute another note', () => {
  const directory = Directory.create(create(example()));
  const folder = { view: 'library', folder: 'unfiled', group: 'Unspecified' };
  assert.deepEqual(directory.path({ ...folder, group: 'missing' }), []);
  assert.deepEqual(directory.path({ ...folder, id: 'missing' }), []);
  assert.deepEqual(
    directory.path({ ...folder, id: 'n' }).map((step) => step.title),
    ['All notes', 'Same label'],
  );
  const empty = Directory.create(create({ ...example(), notes: {} }));
  assert.deepEqual(empty.roots, []);
  assert.deepEqual(empty.path({ view: 'library' }), []);
});

test('Body search, matching labels and collections retain distinct identities', () => {
  const index = create(example());
  assert.equal(
    index.search('needle').length,
    1,
    'Body search finds a note without matching its title',
  );
  assert.equal(index.search('Same label').length, 5, 'Duplicate labels retain distinct identities');
  for (const theme of ['x', 'y'])
    assert.equal(index.search('', { collection: { type: 'theme', id: theme } })[0].record.id, 'n');
  assert.deepEqual(
    index.search('', { collection: { type: 'standalone' } }).map((x) => x.record.id),
    ['isolated'],
  );
});

test('Filtered and isolated neighbourhoods preserve the selected record', () => {
  const index = create(example());
  assert.deepEqual(
    index.neighbourhood({ seed: 'isolated', filters: {} }).nodes.map((n) => n.id),
    ['isolated'],
  );
  let result = index.neighbourhood({ seed: 'a', hops: 1, filters: { status: 'Accepted' } });
  assert.equal(result.edges.length, 0);
  assert.equal(result.nodes[0].id, 'a');
  result = index.neighbourhood({ seed: 'a', full: true, filters: { status: 'Accepted' } });
  assert.equal(result.edges.length, 0);
  assert.deepEqual(
    result.nodes.map((n) => n.id),
    ['a'],
    'Full graph retains accepted-only semantics and selected root',
  );
});

test('Collapsing branches preserves shared neighbours with another path', () => {
  const index = create(example());
  let result = index.neighbourhood({
    seed: 'a',
    hops: 1,
    expanded: ['b', 'c'],
    collapsed: ['b'],
    filters: {},
  });
  assert.ok(
    result.nodes.some((n) => n.id === 'd'),
    'Collapsing one branch retains another route to shared neighbour',
  );
  result = index.neighbourhood({
    seed: 'a',
    hops: 1,
    expanded: ['b', 'c'],
    collapsed: ['b', 'c'],
    filters: {},
  });
  assert.ok(!result.nodes.some((n) => n.id === 'd'));
});

test('Node and edge limits report omissions and keep the inspected connection', () => {
  const index = create(example());
  const result = index.neighbourhood({ seed: 'a', hops: 2, filters: {} }, { nodes: 2, edges: 1 });
  assert.equal(result.nodes.length, 2);
  assert.ok(result.omitted > 0);

  const inspected = index.neighbourhood(
    { seed: 'a', hops: 2, inspected: 'cd' },
    { nodes: 8, edges: 1 },
  );
  assert.deepEqual(
    inspected.edges.map((edge) => edge.id),
    ['cd'],
  );
  assert.equal(inspected.hiddenEdges, 4);
});

test('Hiding note navigation leaves search and explicit selection available', () => {
  const model = example();
  const index = create(model);
  const originalModel = JSON.stringify(model);
  const withoutNotes = index.neighbourhood({
    seed: 'a',
    full: true,
    filters: { showNotes: false },
  });
  assert.deepEqual(withoutNotes.nodes.map((n) => n.id).sort(), ['a', 'b', 'c', 'd']);
  assert.ok(withoutNotes.edges.every((e) => !e.navigation));
  assert.ok(
    !index
      .neighbourhood({ seed: 'a', hops: 3, filters: { showNotes: false } })
      .nodes.some((n) => n.id === 'n'),
  );
  assert.deepEqual(
    index.neighbourhood({ seed: 'isolated', filters: { showNotes: false } }).nodes.map((n) => n.id),
    ['isolated'],
    'An explicitly focused note remains readable',
  );
  assert.equal(index.search('needle').length, 1, 'Graph visibility does not filter the Library');
  assert.equal(
    JSON.stringify(model),
    originalModel,
    'Toggling notes never removes stored knowledge',
  );
});

test('Claims about notes remain visible without note navigation', () => {
  const model = example();
  const { claims, relations } = model;
  const originalModel = JSON.stringify(model);
  /** @type {LibraryClaim} */
  const noteClaim = {
    ...claims.ab,
    id: 'documentation',
    subject: { id: 'b', label: 'b' },
    object: { id: 'n', label: 'n' },
    status: 'Accepted',
    origin: 'Explicit',
    kind: 'Idea',
    themes: [],
  };
  const noteValue = {
    ...noteClaim,
    id: 'note-value',
    subject: { id: 'isolated', label: 'Isolated' },
    object: { id: 'value', label: 'Value', literal: true },
  };
  const endpointModel = create({
    ...model,
    claims: { ...claims, documentation: noteClaim, 'note-value': noteValue },
    relations: [
      ...relations,
      {
        id: 'documentation',
        from: 'b',
        to: 'n',
        kind: 'claim',
        label: 'documents',
        knowledge_kind: 'Idea',
        status: 'Accepted',
        origin: 'Explicit',
        themes: [],
      },
    ],
  });
  const endpoints = endpointModel.neighbourhood({
    full: true,
    seed: null,
    filters: { showNotes: false },
  });
  assert.ok(
    endpoints.nodes.some((n) => n.id === 'n'),
    'A note used as a claim endpoint stays visible',
  );
  assert.ok(
    endpoints.nodes.some((n) => n.id === 'isolated'),
    'A note with a literal claim stays visible',
  );
  assert.ok(endpoints.edges.some((e) => e.id === 'documentation'));
  assert.ok(endpoints.edges.every((e) => !e.navigation));
  const acceptedNotes = endpointModel.neighbourhood({
    full: true,
    seed: null,
    filters: { showNotes: false, status: 'Accepted' },
  });
  assert.deepEqual(acceptedNotes.nodes.map((n) => n.id).sort(), ['b', 'isolated', 'n']);
  assert.equal(
    JSON.stringify(model),
    originalModel,
    'Toggling notes never removes stored knowledge',
  );
});

test('Scaling a branch preserves its anchor and the original layout', () => {
  const placed = {
    root: { x: 20, y: -10 },
    neighbour: { x: 70, y: 90 },
    hidden: { x: -30, y: 40 },
  };
  assert.deepEqual(scalePositions(placed, 2, 'root'), {
    root: { x: 20, y: -10 },
    neighbour: { x: 120, y: 190 },
    hidden: { x: -80, y: 90 },
  });
  assert.deepEqual(placed.neighbour, { x: 70, y: 90 }, 'Spacing preserves the saved input layout');
  assert.deepEqual(scalePositions({}, 2, 'missing'), {});
});

test('Motion updates only restart when layout options change', () => {
  /** @type {BranchOptions[]} */
  const updates = [];
  let starts = 0,
    stops = 0;
  const motion = layout({
    setOptions: (options) => updates.push(options),
    startSimulation: () => starts++,
    stopSimulation: () => stops++,
  });
  motion.update(true);
  motion.update(true);
  assert.equal(starts, 1, 'Reading/selection does not restart an unchanged live layout');
  motion.update(false);
  motion.update(false, 150);
  assert.equal(starts, 1, 'Changing spacing while paused does not start motion');
  assert.equal(updates.at(-1).physics.enabled, false);
  assert.equal(updates.at(-1).physics.stabilization.enabled, false);
  assert.ok(stops > 0, 'Leaving an active graph stops simulation');
  motion.update(true, 150);
  assert.equal(starts, 2, 'Motion can resume with the new spacing');
  const fullRepulsion = updates.at(-1).physics.barnesHut.gravitationalConstant;
  motion.update(true, 150, true);
  assert.equal(starts, 3, 'Changing graph mode applies its forces even when motion is already on');
  assert.ok(
    Math.abs(updates.at(-1).physics.barnesHut.gravitationalConstant) > Math.abs(fullRepulsion),
  );
  motion.update(true, 150, true);
  assert.equal(starts, 3, 'An unchanged focused layout is not restarted');
  motion.update(true, 150, false);
  assert.equal(updates.at(-1).physics.barnesHut.gravitationalConstant, fullRepulsion);
});
