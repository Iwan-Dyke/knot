const assert = require('node:assert/strict');
const { test } = require('node:test');
const { body, submission, themeChoices } = require('../src/knot/presentation/library_editor.js');

test('Unchanged text preserves exact line endings, even when mixed', () => {
  for (const original of ['a\nb', 'a\r\nb', 'a\rb', 'a\rb\r\nc\n']) {
    assert.equal(body(original, original.replace(/\r\n?/g, '\n')), original);
  }
  assert.equal(body('a\r\nb', 'a\nc\n'), 'a\r\nc\r\n');
  assert.equal(body('a\r\nb\n', 'a\nc\n'), 'a\nc\n');
});

test('Only a revision sends an expected version and only creation sets authorship', () => {
  /** @type {EditorNavigation} */
  const navigation = { links: [], themes: [] };
  /** @type {EditorNote} */
  const existing = {
    note: 'draft',
    body: 'first',
    title: 'Initial',
    format: 'org',
    author: null,
    revision: 'previous',
  };
  const fields = { title: '', author: '', body: 'new text', format: 'markdown', navigation };
  /** @type {Pick<NoteSubmission,'note'|'body'|'title'|'navigation'>} */
  const content = { note: 'draft', body: 'new text', title: null, navigation };
  assert.deepEqual(submission({ ...existing, creating: false }, fields), {
    ...content,
    expected: 'previous',
  });
  assert.deepEqual(submission({ ...existing, creating: true }, fields), {
    ...content,
    author: null,
    format: 'markdown',
  });
});

test('A renamed or missing theme keeps its saved name and position', () => {
  const saved = [
    { id: 'one', label: 'Original' },
    { id: 'two', label: 'Retired' },
  ];
  const additional = { id: 'three', label: 'Another' };
  const catalogue = [{ id: 'one', label: 'Renamed' }, additional];
  assert.deepEqual(themeChoices(saved, catalogue), [...saved, additional]);
  assert.deepEqual(themeChoices(saved, null), saved);
  assert.equal(saved.length, 2);
});

test('A failed request keeps its cause and leaves private text out of the message', async (t) => {
  const { client } = require('../src/knot/presentation/library_editor.js');
  const cause = new Error('A private diagnostic');
  t.mock.method(globalThis, 'fetch', async () => {
    throw cause;
  });
  const session = client({ base: 'http://example.invalid/', token: 'synthetic' });
  await assert.rejects(session.read('draft'), (error) => {
    assert.ok(error instanceof Error);
    assert.equal(error.cause, cause);
    assert.match(error.message, /draft is still here/);
    assert.doesNotMatch(error.message, /private diagnostic/);
    return true;
  });
});
