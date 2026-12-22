const assert = require('node:assert/strict');
const { snapshot } = require('./support.cjs');

/** @param {BrowserPage} page */
function selection(page) {
  return page.evaluate(() => knotLibrary.selection);
}

/** @param {LibrarySession} session */
async function openLongNote({ page, ids }) {
  const main = page.locator('#main-panel');
  const position = () => main.evaluate((node) => node.scrollTop);
  // Extend only this page's formatted projection. The pinned older body stays intact.
  await page.evaluate((id) => {
    const { bodies, notes } = knotLibrary.index.model;
    bodies[notes[id].body].html.markdown +=
      '<p><a href="#" data-anchor="text-last-entry">Last entry</a></p>' +
      '<p>Another trial observation.</p>'.repeat(90) +
      '<h2 id="text-last-entry">Final observation</h2>';
  }, ids.garden);
  await page.locator('#knowledge-search').fill('garden');
  await page.locator('#search-results .record-choice').first().waitFor();
  await page.getByRole('button', { name: 'Folders', exact: true }).click();
  const tree = page.getByRole('tree', { name: 'Note folders' });
  await tree.getByRole('treeitem', { name: /^Community garden project/ }).click();
  await tree.getByRole('treeitem', { name: 'Community garden plan' }).click();
  const reader = page.locator('#reader-panel');
  const note = await selection(page);
  assert.equal(note.id, ids.garden);
  assert.equal(note.group, ids.project);
  await reader.getByText('Reading options', { exact: true }).click();
  await reader.getByRole('button', { name: 'Increase reading text size' }).click();
  await main.evaluate((node) => (node.scrollTop = 1190));
  assert.equal(await position(), 1190);
  return note;
}

/** @param {LibrarySession} session */
async function filterConnections({ page, ids }) {
  const filters = page.locator('.graph-filters > summary');
  await page.locator('#explore-selection').click();
  assert.equal(await page.locator('#node-spacing').isVisible(), false);
  const stage = page.locator('.map-stage');
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  await stage.waitFor();
  const note = page.locator('#graph-note');
  assert.match(await note.locator('table').innerText(), /Not yet recorded/);
  await note.getByRole('link', { name: 'Last entry' }).click();
  const final = note.getByRole('heading', { name: 'Final observation' });
  assert.ok(
    await final.evaluate((el) => {
      const bounds = el.closest('#main-panel').getBoundingClientRect();
      const heading = el.getBoundingClientRect();
      return heading.top >= bounds.top && heading.bottom <= bounds.bottom;
    }),
    'The anchor targets the graph copy, even with the same note open in Library',
  );
  await page.locator('#main-panel').evaluate((el) => (el.scrollTop = 0));
  const before = await camera();
  await stage.hover();
  await page.mouse.wheel(0, -100);
  await page.waitForFunction(
    (r) => knotLibrary.graph.getState().mapOpen.camera.radius < r,
    before.radius,
  );
  assert.ok((await camera()).radius > before.radius * 0.85, 'A wheel notch makes a small step');
  assert.equal((await selection(page)).id, ids.garden);
  await filters.click();
  await page.locator('#claim-status').selectOption('Accepted');
  await filters.click();
  assert.match(await filters.innerText(), /Accepted only/);
  assert.match(await page.locator('#graph-status').innerText(), /hidden by filters/);
  assert.ok(await final.isVisible(), 'A connection filter keeps the selected note readable');
  await page.locator('#clear-filters').click();
  assert.equal(await page.locator('#clear-filters').isVisible(), false);
}

/** @param {LibrarySession} session @param {number} width */
async function inspectPinnedSource({ page, ids }, width) {
  const reader = page.locator('#reader-panel');
  if (width < 700) await page.locator('#jump-context').click();
  const project = page.locator('.connection').filter({ hasText: 'Community garden project' });
  await project.getByRole('button', { name: 'Inspect' }).press('Enter');
  const inspector = page.locator('#active-relationship');
  assert.match(await inspector.innerText(), /Saved navigation/);
  await project.locator('a').click();
  assert.equal((await selection(page)).id, ids.project);
  const claim = page.locator('.connection').filter({ hasText: 'Accepted' });
  await claim.getByRole('button', { name: 'Inspect' }).press('Enter');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'active-relationship');
  assert.match(await inspector.innerText(), /Claim · Accepted · Explicit/);
  assert.match(await inspector.innerText(), /not a measured result/);
  const quote = await inspector.locator('blockquote').first().textContent();
  await inspector.getByRole('button', { name: 'Open pinned source' }).first().click();
  assert.equal((await selection(page)).revision, ids.cited_revision);
  assert.ok((await reader.innerText()).includes(quote));
  assert.ok(!(await reader.innerText()).includes('still under discussion'));
  await page.goBack();
  assert.equal(await page.evaluate(() => document.activeElement.id), 'active-relationship');
  assert.ok(await inspector.locator('blockquote').first().isVisible());
}

/** @param {LibrarySession} session */
async function checkMapHistory({ page, ids }) {
  const stage = page.locator('.map-stage');
  const inspector = page.locator('#active-relationship');
  await page.locator('#whole-map').click();
  const widthBefore = await stage.evaluate((s) => s.clientWidth);
  await page.locator('.map-landmark').first().click();
  assert.equal(await stage.evaluate((s) => s.clientWidth), widthBefore);
  const region = await selection(page);
  await page.locator('#back-selection').click();
  await page.waitForFunction(() => knotLibrary.selection.map === 'all');
  await page.locator('#back-selection').click();
  await page.waitForFunction(() => !knotLibrary.selection.map);
  assert.equal((await selection(page)).id, ids.project);
  assert.ok(await inspector.locator('blockquote').first().isVisible());
  await page.goForward();
  assert.equal((await selection(page)).map, 'all');
  await page.goForward();
  assert.deepEqual(await selection(page), region);
  await page.goBack();
  await page.goBack();
  await page.goBack();
  assert.equal((await selection(page)).id, ids.garden);
}

/** @param {LibrarySession} session @param {Awaited<ReturnType<typeof openLongNote>>} note */
async function returnToNote({ page }, note) {
  const main = page.locator('#main-panel');
  const position = () => main.evaluate((node) => node.scrollTop);
  await page.locator('#read-selection').press('Enter');
  assert.deepEqual(await selection(page), note);
  assert.equal(await position(), 1190);
  assert.ok(
    await main.evaluate((panel) => {
      const bounds = panel.getBoundingClientRect();
      const focus = document.activeElement.getBoundingClientRect();
      return (
        panel.contains(document.activeElement) &&
        focus.top >= bounds.top &&
        focus.bottom <= bounds.bottom
      );
    }),
    'Keyboard focus stays visible at the restored reading position',
  );
  assert.equal(await page.locator('#knowledge-search').inputValue(), 'garden');
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'library');
  assert.deepEqual(await selection(page), note);
  assert.equal(await position(), 1190);
  assert.ok(await main.evaluate((el) => el.scrollWidth <= el.clientWidth));
}

/** @param {LibrarySession} session */
async function checkReadingJourney(session) {
  const { page, folder } = session;
  const url = snapshot(folder, 'library') + '#view=library';
  for (const width of [1440, 360]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto('about:blank');
    await page.goto(url);

    const note = await openLongNote(session);
    await page.locator('#view-questions').press('Enter');
    assert.equal(await page.locator('.question-row').count(), 2);
    await page.locator('#view-library').press('Enter');
    assert.deepEqual(await selection(page), note);
    assert.equal(await page.locator('#main-panel').evaluate((el) => el.scrollTop), 1190);
    assert.equal(await page.locator('#knowledge-search').inputValue(), 'garden');
    await filterConnections(session);
    await inspectPinnedSource(session, width);
    await checkMapHistory(session);
    await returnToNote(session, note);
  }
  console.log('Long reading, filtered connections, pinned evidence and return journeys passed.');
}

module.exports = { checkReadingJourney };
