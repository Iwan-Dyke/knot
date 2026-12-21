/* Read a selected note in place while continuing to investigate the graph. */
const assert = require('node:assert/strict');
const { nextPaint, snapshot } = require('./support.cjs');

/** @param {LibrarySession} session */
async function selectNote({ page, folder, ids }) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(snapshot(folder, 'demo'));
  const stage = page.locator('.map-stage');
  const sheet = page.locator('#map-sheet');
  await stage.locator('[data-record="' + ids.trial_note + '"]').click();
  await nextPaint(page);
  assert.match(await sheet.innerText(), /Proposed method/);
  const text = page.locator('#graph-note');
  assert.match(await text.locator('p').last().innerText(), /fictional planning note/);
  await stage.locator('[data-record="' + ids.trial + '"]').hover();
  assert.ok(await text.getByRole('heading', { name: 'Proposed method' }).isVisible());
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.trial_note);
  await page.mouse.move(0, 0);
  const arrow = stage.locator('.map-verb').first();
  await arrow.press('Enter');
  assert.ok(await page.locator('#active-relationship').isVisible());
  assert.ok(await text.isHidden());
  await page.keyboard.press('Escape');
  assert.match(await text.innerText(), /Proposed method/);
  assert.ok(await arrow.evaluate((el) => el === document.activeElement));
}

/** @param {LibrarySession} session */
async function checkAssociations({ page, ids }) {
  // Follow a note to a project with several notes. Retain the one just read.
  await page.locator('.map-stage [data-record="' + ids.project + '"]').press('Enter');
  const note = page.locator('#graph-note');
  const title = note.getByRole('link');
  assert.equal(await title.innerText(), 'Rainwater trial');
  const next = note.getByRole('button', { name: 'Next associated note' });
  await next.press('Enter');
  assert.ok(await next.evaluate((el) => el === document.activeElement));
  const other = await title.innerText();
  assert.notEqual(other, 'Rainwater trial');
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.project);
  await title.click();
  assert.equal(await page.locator('#selection-title').innerText(), other);
  await page.goBack();
  assert.equal(await title.innerText(), other);
  await note.getByRole('button', { name: 'Previous associated note' }).click();
  assert.match(await note.innerText(), /Proposed method/);

  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  assert.ok(await note.isHidden(), 'Accepted only excludes note associations');
  await page.locator('#clear-filters').click();
  assert.ok(await note.isVisible());
}

/** @param {BrowserPage} page */
async function checkOpening(page) {
  assert.ok(
    await page.locator('#graph-note .note-body').evaluate((body) => {
      const bounds = body.closest('#main-panel').getBoundingClientRect();
      const top = body.getBoundingClientRect().top;
      const line = parseFloat(getComputedStyle(body).lineHeight);
      return top >= bounds.top && top + line <= bounds.bottom;
    }),
    'The selected note starts in view',
  );
}

/** @param {LibrarySession} session */
async function checkLayouts({ page, folder, ids }) {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(snapshot(folder) + '#view=graph&id=' + encodeURIComponent(ids.reading));
  const note = page.locator('#graph-note');
  const code = note.locator('pre code');
  assert.match(await code.innerText(), /question -> observation -> review/);
  assert.equal(await note.locator('li').count(), 3);
  const tools = page.locator('#live-tools > summary');
  await tools.click();
  await page.locator('#full-graph').click();
  assert.ok(await code.isVisible());
  await page.locator('#focused-graph').click();
  await tools.click();
  assert.ok(await code.isVisible());
  await nextPaint(page);
  const branch = () => page.evaluate(() => knotLibrary.graph.network.getPositions());
  const positions = await branch();
  const position = await page.evaluate((id) => {
    const network = knotLibrary.graph.network;
    return network.canvasToDOM(network.getPosition(id));
  }, ids.garden);
  await page.locator('#graph-canvas canvas').click({ position });
  await note.locator('table').waitFor();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.garden);
  await checkOpening(page);
  const main = page.locator('#main-panel');
  assert.ok(await main.evaluate((el) => el.scrollWidth <= el.clientWidth));
  const opacity = () =>
    page.evaluate(({ concept, garden, reading }) => {
      const nodes = knotLibrary.graph.network.body.data.nodes;
      return [concept, garden, reading].map((id) => nodes.get(id).opacity);
    }, ids);
  assert.deepEqual(await opacity(), [0.1, 1, 1]);
  await page.locator('#graph-canvas canvas').click({ position: { x: 6, y: 6 } });
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.reading);
  assert.deepEqual(await opacity(), [1, 1, 1]);
  assert.deepEqual(await branch(), positions, 'Selection preserves the branch layout');
}

/** @param {LibrarySession} session */
async function checkIsolated({ page, folder, ids }) {
  const note = page.locator('#graph-note');
  await page.goto(snapshot(folder, 'demo') + '#view=graph&id=' + encodeURIComponent(ids.isolated));
  await page.locator('.map-landmark[aria-current="true"]').press('Enter');
  assert.match(await page.locator('#graph-status').innerText(), /No saved connections/);
  assert.match(await note.innerText(), /no theme, entity or outgoing link/);
  await checkOpening(page);

  // A snapshot built without a formatter must keep the source literal.
  await page.evaluate((id) => {
    const model = knotLibrary.index.model;
    model.bodies[model.notes[id].body] = { text: '<strong>Literal text</strong>', html: {} };
  }, ids.isolated);
  await page.locator('#read-selection').click();
  await page.locator('#explore-selection').click();
  assert.equal(await note.locator('pre').innerText(), '<strong>Literal text</strong>');
  assert.equal(await note.locator('strong').count(), 0);
}

/** @param {LibrarySession} session */
async function checkGraphNotes(session) {
  const { page } = session;
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await selectNote(session);
  await checkAssociations(session);
  await checkLayouts(session);
  await checkIsolated(session);
  await page.goto('about:blank');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  console.log('Graph note selection, association filters, history and narrow layouts passed.');
}

module.exports = { checkGraphNotes };
