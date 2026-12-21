const assert = require('node:assert/strict');
const path = require('node:path');
const { snapshot } = require('./support.cjs');

/** @param {LibrarySession} session */
async function checkFolders({ page }) {
  assert.equal(await page.locator('#view-graph').getAttribute('aria-pressed'), 'true');
  assert.equal(
    await page.locator('#node-spacing').isVisible(),
    false,
    'Graph layout controls appear after there is a graph to adjust',
  );
  assert.equal(await page.locator('#context-panel').isVisible(), false);
  assert.equal(await page.locator('#layout-toggle').isDisabled(), true);
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.network),
    null,
    'The overview needs no live network instance',
  );
  await page.locator('#view-library').click();
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.network),
    null,
    'Library needs no graph instance',
  );
  const reader = page.locator('#reader-panel');
  assert.equal(await page.locator('#knowledge-search').isVisible(), true);
  assert.equal(await page.locator('#search-results').isVisible(), false);
  await page.locator('#knowledge-search').fill('independent question');
  await page.locator('#search-results .record-choice').first().waitFor();
  await page.locator('#knowledge-search').fill('');
  await page.locator('#search-results').waitFor({ state: 'hidden' });
  const tree = page.getByRole('tree', { name: 'Note folders' });
  assert.equal(await tree.getByRole('treeitem', { name: /^Unfiled/ }).count(), 0);
  assert.equal(await reader.locator('.note-entry').count(), 8);
  await tree.getByRole('treeitem', { name: /^Note kinds/ }).click();
  await tree.getByRole('treeitem', { name: /^Question/ }).click();
  const folderURL = page.url();
  const file = reader.locator('.note-entry').first();
  const noteId = new URL(await file.getAttribute('href'), folderURL).hash;
  await file.click();
  assert.equal(await page.locator('#selection-title').innerText(), 'An independent question');
  const exactSource = reader.getByRole('button', { name: 'Exact source' });
  assert.equal(await exactSource.isVisible(), false);
  await reader.getByText('Reading options', { exact: true }).click();
  await exactSource.click();
  assert.ok(await reader.locator('pre.source-text').isVisible());
  assert.equal(new URL(page.url()).hash, noteId);
  assert.equal(await page.locator('#folder-path a').count(), 3);
  await page.goBack();
  assert.equal(page.url(), folderURL);
  await page.reload();
  assert.ok(await reader.locator('.note-entry').count());
  await page.locator('#folder-path').getByRole('link', { name: 'All notes' }).click();
  assert.equal(await page.locator('#selection-title').innerText(), 'All notes');
  await tree.getByRole('treeitem', { name: /^Subjects/ }).click();
  await tree.getByRole('treeitem', { name: /^Community garden project/ }).click();
  await reader.locator('.note-entry').first().click();
  assert.equal(await page.locator('#folder-path a').last().innerText(), 'Community garden project');
  await page.locator('#folder-path').getByRole('link', { name: 'All notes' }).click();
}

/** @param {LibrarySession} session */
async function checkIsolatedNote({ page, folder, ids }) {
  await page.locator('#view-library').click();
  await page.locator('#knowledge-search').fill('independent question');
  await page
    .locator('#search-results .record-choice')
    .filter({ hasText: 'An independent question' })
    .first()
    .waitFor();
  await page.locator('#search-results .record-choice').first().click();
  assert.equal(await page.locator('#reader-panel h1').innerText(), 'An independent question');
  await page.locator('#explore-selection').click();
  assert.equal(
    await page.locator('.map-landmark[aria-current=true]').getAttribute('data-record'),
    ids.isolated,
  );
  assert.match(await page.locator('#graph-status').innerText(), /No saved connections/);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#focused-graph').click();
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 1);
  assert.equal(await page.locator('#layout-toggle').isDisabled(), true);
  assert.equal(
    await page.evaluate(
      (id) => Math.round(knotLibrary.graph.network.getPosition(id).x),
      ids.isolated,
    ),
    0,
  );
  await page.screenshot({ path: path.join(folder, 'isolated-graph.png') });
}

/** @param {LibrarySession} session */
async function checkRevisions({ page, ids }) {
  await page.evaluate((id) => knotLibrary.navigate({ view: 'library', id }), ids.garden);
  assert.ok((await page.locator('#reader-panel').innerText()).includes('still under discussion'));
  assert.ok((await page.locator('#context-content').innerText()).includes('Backlinks'));
  await page.evaluate((id) => knotLibrary.navigate({ view: 'library', id }), ids.reading);
  assert.equal(await page.locator('#reader-panel h1').innerText(), 'Water conservation');
  assert.equal(await page.locator('#reader-panel pre').count(), 1);
  await page.goBack();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.garden);
  await page.goForward();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.reading);
  await page.evaluate((id) => knotLibrary.navigate({ view: 'library', id }), ids.curated);
  assert.ok((await page.locator('#reader-panel').innerText()).includes('Example curator'));
  await page.locator('#reader-panel .evidence-card').first().locator(':scope > summary').click();
  await page
    .locator('#reader-panel')
    .getByRole('button', { name: 'Open pinned source' })
    .first()
    .click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.revision), ids.cited_revision);
  assert.ok(
    !(await page.locator('.reader-content').innerText()).includes('still under discussion'),
  );
}

/** @param {LibrarySession} session */
async function checkGraphReturn({ page, folder, ids }) {
  await page.evaluate(
    (id) => knotLibrary.navigate({ view: 'graph', id }, { focus: true }),
    ids.project,
  );
  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  assert.ok(
    await page.evaluate(() =>
      knotLibrary.graph.visible.edges.every((e) => e.status === 'Accepted'),
    ),
  );
  await page.locator('#claim-status').selectOption('all');
  const seedBefore = await page.evaluate(() => knotLibrary.graph.seed);
  await page.locator('#connection-list .connection a').first().click();
  assert.notEqual(await page.evaluate(() => knotLibrary.graph.seed), seedBefore);
  await page.goBack();
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.seed),
    seedBefore,
    'Back restores the prior graph root',
  );
  assert.ok(
    (await page.locator('#context-content').innerText()).includes('Historical relationships'),
  );
  await page.screenshot({ path: path.join(folder, 'graph.png') });
  await page.locator('#view-library').click();
  await page.evaluate((id) => knotLibrary.navigate({ view: 'library', id }), ids.garden);
  await page.screenshot({ path: path.join(folder, 'library.png') });
  assert.equal(await page.evaluate(() => localStorage.length), 0);
  await page.locator('#search-options').evaluate((options) => options.setAttribute('open', ''));
  await page.locator('#record-filter').selectOption('note');
  await page.locator('#knowledge-search').fill('');
  await page.waitForFunction(
    () => document.querySelectorAll('#search-results .record-choice').length === 8,
  );
  assert.equal(await page.locator('#search-results .record-choice').count(), 8);
  await page.locator('#main-panel').evaluate((node) => (node.scrollTop = 150));
  const readerScroll = await page.locator('#main-panel').evaluate((node) => node.scrollTop);
  await page.locator('#view-graph').click();
  await page.locator('#view-library').click();
  assert.equal(
    await page.locator('#main-panel').evaluate((node) => node.scrollTop),
    readerScroll,
    'View switches preserve reader scroll',
  );
  await page.evaluate(() => knotLibrary.navigate({ view: 'graph', id: 'urn:example:missing' }));
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.visible.nodes.length),
    0,
    'An absent record does not show a different graph root',
  );
  assert.ok((await page.locator('#selection-title').innerText()).includes('Not included'));
}

/** @param {LibrarySession} session */
async function checkDemoRoute({ page, folder, ids }) {
  await page.goto(snapshot(folder, 'demo'));
  assert.equal(await page.evaluate(() => knotLibrary.graph.seed), ids.project);
  await page.locator('.map-stage [aria-current=true]').waitFor();
  assert.ok(await page.evaluate(() => knotLibrary.graph.visible.nodes.length >= 8));
  assert.ok(await page.evaluate(() => knotLibrary.graph.visible.edges.length >= 8));
  await page.locator('#live-tools > summary').click();
  await page.locator('#focused-graph').click();
  const drawnEdges = () => page.evaluate(() => knotLibrary.graph.network.body.data.edges.length);
  const treeEdges = await drawnEdges();
  assert.equal(await page.locator('#cross-links').isChecked(), false);
  await page.locator('#cross-links').check();
  assert.ok((await drawnEdges()) > treeEdges);
  await page.locator('#cross-links').uncheck();
  await page.screenshot({ path: path.join(folder, 'example-start.png') });
  await page.locator('#view-library').click();
  assert.ok((await page.locator('#reader-panel .history-row a').count()) > 1);
  await page.locator('#search-options > summary').click();
  await page.getByText('More note collections', { exact: true }).click();
  const standalone = page.getByRole('button', { name: 'Standalone notes', exact: true });
  await standalone.click();
  assert.equal(await standalone.getAttribute('aria-current'), 'true');
  assert.equal(await page.locator('#collection-title').innerText(), 'Standalone notes');
  await page.locator('#view-graph').click();
  await page.reload();
  assert.equal(await page.evaluate(() => knotLibrary.graph.seed), ids.project);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#focused-graph').click();
  await page.locator('#hop-more').click();
  assert.ok(
    await page.evaluate(
      (id) => knotLibrary.graph.visible.nodes.some((n) => n.id === id),
      ids.decision,
    ),
  );
  assert.equal(await page.evaluate(() => knotLibrary.graph.full), false);
}

/** @param {LibrarySession} session */
async function checkDirectLink({ context, folder, ids }) {
  const direct = await context.newPage();
  try {
    await direct.goto(
      snapshot(folder, 'demo') + '#view=library&id=' + encodeURIComponent(ids.isolated),
    );
    assert.equal(
      await direct.evaluate(() => knotLibrary.graph.network),
      null,
      'Explicit Library routes override the demo start without constructing a graph',
    );
    assert.equal(await direct.locator('#reader-panel h1').innerText(), 'An independent question');
  } finally {
    await direct.close();
  }
}

/** @param {LibrarySession} session */
async function checkHistory(session) {
  await checkIsolatedNote(session);
  await checkRevisions(session);
  await checkGraphReturn(session);
  await checkDemoRoute(session);
  await checkDirectLink(session);
}

/** @param {LibrarySession} session */
async function checkNarrow({ page, folder }) {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.locator('#toggle-navigation').click();
  assert.equal(await page.locator('#navigation-panel').isVisible(), true);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({ path: path.join(folder, 'narrow.png') });
  await page.goto(snapshot(folder, 'library') + '#view=library');
  assert.ok(await page.locator('#knowledge-search').isVisible());
  const tree = page.getByRole('tree', { name: 'Note folders' });
  await tree.getByRole('treeitem', { name: /^Note kinds/ }).click();
  await tree.getByRole('treeitem', { name: /^Question/ }).click();
  await tree.getByRole('treeitem', { name: 'An independent question' }).click();
  assert.equal(await page.locator('#selection-title').innerText(), 'An independent question');
}

module.exports = { checkFolders, checkHistory, checkNarrow };
