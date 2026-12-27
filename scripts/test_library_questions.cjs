const { test } = require('node:test');
const assert = require('node:assert/strict');
const { hash, route } = require('../src/knot/presentation/library_model.js');
const { transition } = require('../src/knot/presentation/library_navigation.js');
const Questions = require('../src/knot/presentation/library_question_model.js');
const Pattern = require('../src/knot/presentation/library_question_pattern.js');
const Sparql = require('../src/knot/presentation/library_sparql.js');
const Files = require('../src/knot/presentation/library_question_files.js');

test('Local editors use the versioned Library engines and exact passage identities', () => {
  const client = require('../src/knot/presentation/text_client.js');
  assert.equal(client.contract, 'knot.text/1');
  assert.equal(client.questions.create, Questions.create);
  assert.equal(client.pattern.valid, Pattern.valid);
  assert.equal(client.select, Sparql.select);
  const pin = { revision: 'first', quote: 'Text', locator: {} };
  assert.equal(client.questions.passage(pin), null);
  assert.deepEqual(
    JSON.parse(client.questions.passage({ ...pin, locator: { characterOffset: 0 } })),
    ['first', '0', 'Text'],
  );
});

test('An editor can open the first picker on a minimal question projection', () => {
  const client = require('../src/knot/presentation/text_client.js');
  const index = client.questions.create({ claims: {}, sources: {}, notes: {} });
  /** @type {QuestionSpec} */
  const prefix = { ask: 'claims', steps: [] };
  assert.deepEqual(index.plan(prefix).choices(), index.plan({ ask: 'claims' }).choices());
  assert.deepEqual(prefix.steps, []);
});

test('Local motion matches the offline engine and checks geometry before stepping', () => {
  const client = require('../src/knot/presentation/text_client.js');
  const solver = require('../src/knot/presentation/library_forces.js');
  const world = Float32Array.from([-0.1, 0, 0.1, 0]);
  const expected = world.slice();
  const links = Uint32Array.from([0, 1]);
  const reference = solver(expected, links, { aspect: 1.8 });
  const step = client.createForces(world, links, { aspect: 1.8 });
  for (const pin of [null, { index: 0, x: 0.5, y: -0.5 }, null]) {
    assert.equal(step(100, pin), reference(100, pin));
    assert.deepEqual(world, expected);
  }
  assert.throws(() => step(100, { index: 2, x: 0, y: 0 }), /pin/);
  assert.throws(() => step(NaN), /spacing/);
  assert.throws(() => client.createForces(world, Uint32Array.from([0, 2])), /geometry/);
  assert.throws(() => client.createForces(Float32Array.from([1, NaN]), links), /geometry/);
  assert.throws(() => client.createForces(world, links, { aspect: 0 }), /geometry/);
  assert.deepEqual(world, expected);
});

test('Exact names, aliases and identifiers stay reachable in long lists', () => {
  const matches = Array.from({ length: 150 }, (_, i) => ({
    key: 'urn:test:' + i,
    name: 'Record ' + i,
    hints: ['Previous ' + i],
    count: 1,
  })).reverse();
  for (const search of ['Record 1', '  previous 1 ', 'URN:TEST:1']) {
    const found = Questions.findChoices(matches, search);
    assert.equal(found[0].key, 'urn:test:1');
    assert.ok(found.length > 1);
  }
  assert.equal(Questions.findChoices(matches, '').length, matches.length);
});

test('Saved questions accept canonical shortcuts and preserve hand edits as text', () => {
  const spec = { ask: 'claims', origin: 'Inferred', subject: 'urn:example:a' };
  const query = Sparql.select(spec);
  assert.match(query, /^PREFIX k:/);
  const firstLineSettings = query.trimEnd().split('\n');
  firstLineSettings.unshift(firstLineSettings.pop());
  assert.deepEqual(Sparql.guided(firstLineSettings.join('\n')).question, spec);
  assert.deepEqual(Sparql.guided(query.replaceAll('\n', '\r\n')).question, spec);
  assert.equal(Sparql.guided(query + 'LIMIT 1'), null);
  assert.equal(Sparql.guided(query.replace('origin=Inferred', 'origin=Explicit')), null);
  assert.throws(() => Sparql.select({ ...spec, subject: 'urn:example:x> }' }), /Choose a record/);
  assert.throws(() => Sparql.select({ ...spec, object: '["x","","en+fr"]' }), /Choose a value/);
  assert.throws(() => Sparql.select({ ...spec, origin: 'unknown' }), /valid question filters/);
});

test('Spreadsheet cells preserve line breaks and keep formula-like text inert', () => {
  assert.equal(
    Files.csv([['=1+1', '  @x', 'hi "quoted"\nnext']]),
    '"\'=1+1","\'  @x","hi ""quoted""\nnext"\r\n',
  );
});

/** @param {string} revision @param {number} characterOffset */
function pin(revision, characterOffset) {
  return { revision, quote: 'One passage.', locator: { characterOffset, startLine: 1 } };
}

/**
 * @param {string} id @param {string} subject @param {string} predicate @param {string} object
 * @param {Partial<LibraryClaim>} [changes] @returns {LibraryClaim}
 */
function claim(id, subject, predicate, object, changes = {}) {
  return {
    id,
    subject: { id: subject, label: subject },
    predicate: 'urn:knot:vocab:' + predicate,
    object: { id: object, label: object },
    origin: 'Explicit',
    status: 'Unreviewed',
    lifecycle: 'Active',
    kind: 'Statement',
    themes: [],
    evidence: [pin('first', 0)],
    rationale: 'A test qualification.',
    ...changes,
  };
}

test('Question links and transitions preserve the chosen direction and review independently', () => {
  /** @type {LibraryRoute} */
  const selection = {
    view: 'questions',
    id: 'urn:test:a+b',
    revision: null,
    question: {
      ask: 'claims',
      subject: 's?&',
      predicate: 'urn:test:uses',
      review: 'Accepted',
      origin: 'Inferred',
    },
  };
  assert.deepEqual(route(hash(selection)), selection);
  assert.deepEqual(transition({ view: 'library' }, selection).selection, selection);
  assert.deepEqual(route('#view=graph&ask=shared&subject=ignored'), {
    view: 'graph',
    id: null,
    revision: null,
  });
});

/** @param {LibraryClaim[]} claims @param {Record<string,string[]>} types */
function snapshot(claims, types = {}) {
  const old = {
    note: 'n',
    title: 'Earlier',
    body: '',
    format: 'markdown',
    snapshot: '',
    text_path: '',
    sha256: '',
    text_sha256: '',
  };
  return Questions.create({
    query_types: types,
    claims: Object.fromEntries(claims.map((c) => [c.id, c])),
    notes: { n: /** @type {LibraryNote} */ ({ id: 'n', revision: 'now' }) },
    sources: { first: old, now: { ...old, title: 'Revised' } },
  });
}

test('Only distinct active claims with the same revision, quote and offset share evidence', () => {
  const first = pin('first', 0);
  const extra = pin('first', 32);
  const rows = snapshot([
    claim('a', 'x', 'relatedTo', 'y', { status: 'Accepted', evidence: [first, extra] }),
    claim('b', 'x', 'relatedTo', 'y', { origin: 'Inferred' }),
    claim('c', 'x', 'relatedTo', 'y', { evidence: [pin('now', 0), pin('now', 0)] }),
    claim('d', 'x', 'relatedTo', 'y', { evidence: [extra], lifecycle: 'Superseded' }),
    claim('e', 'x', 'relatedTo', 'y', { evidence: [extra], status: 'Rejected' }),
  ]);
  const matches = rows.run({ ask: 'shared' }).rows;
  assert.deepEqual(
    matches.map((r) => r.claim.id),
    ['a', 'b'],
  );
  assert.deepEqual(matches[0].pins, [first]);
  assert.equal(matches[0].claim.evidence.length, 2);
  assert.equal(rows.run({ ask: 'shared', review: 'Accepted', origin: 'Inferred' }).rows.length, 0);
  assert.deepEqual(
    rows.run({ ask: 'earlier' }).rows.map((r) => r.claim.id),
    ['a', 'b'],
  );
  assert.deepEqual(
    rows.run({ ask: 'citing', record: 'n', revision: 'now' }).rows.map((r) => r.claim.id),
    ['c'],
  );
  assert.equal(rows.run({ ask: 'about', record: 'n' }).rows.length, 0);
  assert.equal(rows.run({ ask: 'about', record: 'y' }).rows.length, 3);
});

test('Decision paths keep each directed, separately reviewed step and bound dense joins', () => {
  const start = claim('made', 'group', 'madeDecision', 'choice', { status: 'Accepted' });
  const middle = claim('about', 'choice', 'decisionAbout', 'trial');
  const end = claim('needs', 'trial', 'dependsOn', 'tank');
  const data = snapshot([start, middle, end, claim('reverse', 'tank', 'dependsOn', 'trial')]);
  const match = data.run({ ask: 'decisions', subject: 'group', object: 'tank' });
  assert.deepEqual(
    match.rows.map((r) => [r.step, r.claim.id]),
    [
      [1, 'made'],
      [2, 'about'],
      [3, 'needs'],
    ],
  );
  assert.equal(data.run({ ask: 'decisions', review: 'Accepted' }).rows.length, 0);
  assert.equal(data.run({ ask: 'decisions', object: 'trial' }).rows.length, 0);
  const parallel = Array.from({ length: 501 }, (_, index) => ({ ...start, id: 'made' + index }));
  const crowded = snapshot([...parallel, middle, end]);
  assert.equal(crowded.run({ ask: 'decisions' }).partial, true);
  assert.equal(crowded.run({ ask: 'decisions' }).rows.length, 1500);
});

test('Shared passages keep related claims adjacent and do not multiply rows for extra pins', () => {
  const a = pin('first', 0),
    b = pin('first', 20);
  const data = snapshot([
    claim('a', 'x', 'relatedTo', 'y', { evidence: [a] }),
    claim('b', 'z', 'relatedTo', 'y', { evidence: [b] }),
    claim('ab', 'x', 'relatedTo', 'z', { evidence: [a, b] }),
    claim('c', 'z', 'relatedTo', 'w', { evidence: [b] }),
  ]);
  assert.deepEqual(
    data.run({ ask: 'shared' }).rows.map((row) => [row.claim.id, row.group, row.pins.length]),
    [
      ['a', 1, 1],
      ['ab', 1, 2],
      ['b', 2, 1],
      ['c', 2, 1],
    ],
  );
});

test('Literal terms stay distinct from endpoints, languages and lexical lookalikes', () => {
  const a = claim('a', 'subject', 'value', 'urn:same');
  const b = claim('b', 'subject', 'value', 'urn:same', {
    object: { id: 'urn:same', label: 'value', literal: true, language: 'en' },
  });
  const c = { ...b, id: 'c', object: { ...b.object, language: 'de' } };
  const data = snapshot([a, b, c]);
  for (const item of [a, b, c]) {
    const matches = data.run({ ask: 'claims', object: Questions.objectKey(item.object) }).rows;
    assert.deepEqual(
      matches.map((r) => r.claim.id),
      [item.id],
    );
  }
  assert.deepEqual(
    data.run({ ask: 'about', record: 'urn:same' }).rows.map((r) => r.claim.id),
    ['a'],
  );
});

test('Connected queries join on an RDF term, even when following a literal back to its subject', () => {
  const object = { id: 'note', label: 'note', literal: true, language: 'en' };
  const data = snapshot(
    [
      claim('a', 'urn:test:first', 'caption', 'note', { object }),
      claim('b', 'urn:test:second', 'caption', 'note', { object }),
      claim('c', 'urn:test:second', 'caption', 'note', { object: { ...object, language: 'de' } }),
      claim('d', 'urn:test:second', 'caption', 'note'),
      claim('e', 'urn:test:third', 'caption', 'note', { object }),
      claim('f', 'urn:test:third', 'uses', 'other'),
      claim('g', 'urn:test:second', 'uses', 'item'),
    ],
    { 'urn:test:first': ['Project'], 'urn:test:second': ['Action'], 'urn:test:third': ['Action'] },
  );
  const spec = {
    ask: 'claims',
    subject: '@Project',
    predicate: 'urn:knot:vocab:caption',
    object: Questions.objectKey(object),
    steps: [
      { from: 1, predicate: 'urn:knot:vocab:caption', reverse: true, target: '@Action' },
      { from: 2, predicate: 'urn:knot:vocab:uses', target: 'urn:test:item' },
    ],
  };
  const file = Sparql.select(spec);
  assert.deepEqual(Sparql.guided(file).question, spec);
  assert.match(file, /"note"@en/);
  assert.equal(Sparql.guided(file.replace('?node2', '?node0')), null);
  const connected = { ...spec, steps: [spec.steps[0]] };
  assert.deepEqual(
    data.run(connected).rows.map((row) => row.claim.id),
    ['a', 'b', 'a', 'e'],
  );
  assert.deepEqual(data.run(spec).rows, [], 'An exact IRI must not match a lexical suffix');
  const any = { ...spec, steps: [spec.steps[0], { from: 2, predicate: 'urn:knot:vocab:uses' }] };
  assert.deepEqual(
    data.run(any).rows.map((row) => row.claim.id),
    ['a', 'b', 'g', 'a', 'e', 'f'],
  );
});

test('A branch binds to the same start and retains distinct parallel assertions', () => {
  const data = snapshot([
    claim('a', 'one', 'uses', 'tool'),
    claim('b', 'one', 'relatedTo', 'idea', { status: 'Accepted' }),
    claim('c', 'another', 'relatedTo', 'idea'),
    claim('d', 'one', 'relatedTo', 'idea', { origin: 'Inferred' }),
    claim('e', 'one', 'relatedTo', 'idea', { lifecycle: 'Superseded' }),
  ]);
  const spec = {
    ask: 'claims',
    predicate: 'urn:knot:vocab:uses',
    steps: [{ from: 0, predicate: 'urn:knot:vocab:relatedTo' }],
  };
  assert.deepEqual(
    data.run(spec).rows.map((row) => [row.path, row.step, row.claim.id]),
    [
      [1, 1, 'a'],
      [1, 2, 'b'],
      [2, 1, 'a'],
      [2, 2, 'd'],
    ],
  );
  assert.deepEqual(
    data.run({ ...spec, origin: 'Explicit' }).rows.map((row) => row.claim.id),
    ['a', 'b'],
  );
  assert.deepEqual(data.run({ ...spec, review: 'Accepted' }).rows, []);
});

test('Narrowing a dense join considers valid choices beyond the 500 match display limit', () => {
  const many = Array.from({ length: 501 }, (_, i) => claim('edge' + i, 'x', 'uses', 'tool' + i));
  const first = claim('start', 'subject', 'via', 'x');
  const spec = {
    ask: 'claims',
    predicate: 'urn:knot:vocab:via',
    steps: [{ from: 1, predicate: 'urn:knot:vocab:uses' }],
  };
  const full = snapshot([first, ...many.slice(0, 500)]).run(spec);
  assert.equal(full.rows.length, 1000);
  assert.equal(full.partial, false);
  const data = snapshot([first, ...many, claim('last', 'tool500', 'has', 'goal')]);
  const plan = data.plan(spec);
  assert.equal(plan.run().partial, true);
  assert.equal(plan.choices().nodes[2].size, 501);
  const narrowed = data.run({
    ...spec,
    steps: [...spec.steps, { from: 2, predicate: 'urn:knot:vocab:has' }],
  });
  assert.deepEqual(
    narrowed.rows.map((row) => row.claim.id),
    ['start', 'edge500', 'last'],
  );
  assert.equal(narrowed.partial, false);
});

test('Removing a connected step drops its subtree and renumbers other branches', () => {
  const steps = [1, 0, 2, 3, 4].map((from, i) => ({ from, predicate: 'urn:test:edge' + i }));
  assert.deepEqual(Pattern.remove(steps, 2), [steps[1], { ...steps[3], from: 2 }]);
  assert.equal(steps[3].from, 3);
});

test('Broken patterns from a file or bookmark cannot silently turn into a wider query', () => {
  const step = { from: 1, predicate: 'urn:test:uses' };
  for (const steps of [
    [],
    [null],
    [{ ...step, from: 2 }],
    [{ ...step, from: -1 }],
    [{ ...step, reverse: 'false' }],
    [{ ...step, target: {} }],
    [{ ...step, unknown: true }],
    Array(Pattern.maxSteps).fill(step),
  ]) {
    const encoded = encodeURIComponent(JSON.stringify(steps));
    assert.equal(route('#view=questions&ask=claims&steps=' + encoded).question.ask, 'invalid');
    assert.throws(() => Sparql.select({ ask: 'claims', steps }), /valid connected conditions/);
  }
  assert.throws(
    () => Sparql.select({ ask: 'claims', steps: [{ ...step, predicate: 'urn:p> ?x' }] }),
    /Choose a record/,
  );
  assert.throws(
    () => Sparql.select({ ask: 'claims', steps: [{ ...step, target: '@Person }' }] }),
    /record type/,
  );
});
