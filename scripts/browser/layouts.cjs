const assert = require('node:assert/strict');
const path = require('node:path');
const { nextPaint, snapshot } = require('./support.cjs');

/** @param {BrowserPage} page */
function physics(page) {
  return page.locator('.map-stage').getAttribute('data-physics');
}

/** @param {BrowserPage} page */
function livePositions(page) {
  return page.evaluate(() => Array.from(knotLibrary.graph.getState().mapOpen.live.positions));
}

/** @param {LibrarySession} session */
async function checkNetworkFilters({ page, ids }) {
  await page.locator('#view-graph').click();
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  await page.locator('.map-stage[data-physics="worker"]').waitFor();
  assert.equal(await page.locator('#node-spacing').isVisible(), true);
  assert.equal(await page.locator('#full-graph').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 14);
  assert.equal(
    await page
      .locator('#graph-layout-controls')
      .innerText()
      .then((s) => s.includes('Live layout moves nodes')),
    false,
  );
  await page.locator('.graph-filters > summary').click();
  await page.locator('#note-links').uncheck();
  assert.deepEqual(
    await page.evaluate(() => knotLibrary.graph.visible.nodes.map((n) => n.id).sort()),
    [ids.project, ids.concept, ids.trial, ids.tank, ids.volunteers, ids.decision].sort(),
  );
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.edges.length), 9);
  assert.ok(await page.evaluate(() => knotLibrary.graph.visible.edges.every((e) => !e.navigation)));
  await page.locator('#view-library').click();
  await page.evaluate((id) => knotLibrary.navigate({ view: 'library', id }), ids.curated);
  assert.ok(
    (await page.locator('#reader-panel').innerText()).includes('Example curator'),
    'Hidden note nodes remain readable in Library',
  );
  await page.evaluate(() => knotLibrary.navigate({ view: 'graph', id: null }));
  assert.equal(await page.locator('#note-links').isChecked(), false);
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 6);
  await page.locator('#note-links').check();
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 14);
  await page.locator('.map-stage[data-physics="worker"]').waitFor();
  await page.evaluate(() => (window.firstBase = document.querySelector('.map-base')));
  await page.locator('#claim-status').selectOption('Accepted');
  assert.equal(await page.locator('#note-links').isDisabled(), true);
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.edges.length), 1);
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 2);
  await page.locator('#claim-status').selectOption('all');
  await page.locator('.graph-filters > summary').click();
}

/** @param {LibrarySession} session */
async function checkNetworkHistory({ page, ids, folder, context }) {
  await page.locator('#node-spacing').focus();
  await page.locator('#node-spacing').press('ArrowRight');
  assert.equal(await page.locator('#node-spacing-value').innerText(), '110%');
  await page.locator('#layout-toggle').click();
  assert.equal(await physics(page), 'paused');
  await page.evaluate((id) => knotLibrary.navigate({ view: 'graph', id }), ids.project);
  assert.equal(await page.locator('#full-graph').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => knotLibrary.graph.visible.nodes.length), 14);
  await page.locator('#layout-toggle').click();
  await page.locator('#view-library').click();
  assert.equal(await physics(page), 'stopped');
  assert.equal(await page.locator('#selection-title').innerText(), 'Community garden project');
  await page.locator('#view-graph').click();
  await page.locator('.map-stage[data-physics="worker"]').waitFor();
  assert.equal(
    await page.evaluate(() => document.querySelector('.map-base') === window.firstBase),
    true,
  );
  assert.equal(context.pages().length, 1, 'Graph modes and Library use the same browser tab');
  await page.goBack();
  assert.equal(await page.locator('#view-library').getAttribute('aria-pressed'), 'true');
  assert.equal(await physics(page), 'stopped');
  await page.goForward();
  assert.equal(await page.locator('#full-graph').getAttribute('aria-pressed'), 'true');
  await page.locator('.map-stage[data-physics="worker"]').waitFor();
  await page.locator('#layout-toggle').click();
  await page.screenshot({ path: path.join(folder, 'live-network.png') });
}

/** @param {LibrarySession} session */
async function checkBranchSpacing({ page, ids }) {
  await page.locator('#focused-graph').click();
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), false);
  assert.equal(await page.evaluate(() => knotLibrary.graph.seed), ids.project);
  await page.locator('.graph-filters > summary').click();
  await page.locator('#note-links').uncheck();
  assert.deepEqual(
    await page.evaluate(() => knotLibrary.graph.visible.nodes.map((n) => n.id).sort()),
    [ids.project, ids.concept, ids.trial, ids.tank, ids.volunteers].sort(),
    'The same note filter applies in Focused mode',
  );
  await page.locator('#note-links').check();
  await page.locator('.graph-filters > summary').click();
  await page.evaluate((id) => knotLibrary.graph.network.moveNode(id, 45, -35), ids.project);
  const beforeSpacing = await page.evaluate(() => knotLibrary.graph.network.getPositions());
  const beforeCamera = await page.evaluate(() => ({
    scale: knotLibrary.graph.network.getScale(),
    position: knotLibrary.graph.network.getViewPosition(),
  }));
  const previousSpacing = Number(await page.locator('#node-spacing').inputValue());
  await page.locator('#node-spacing').focus();
  await page.locator('#node-spacing').press('ArrowRight');
  const nextSpacing = Number(await page.locator('#node-spacing').inputValue());
  const fixedPositions = await page.evaluate(() => knotLibrary.graph.network.getPositions());
  assert.deepEqual(
    fixedPositions[ids.project],
    beforeSpacing[ids.project],
    'The centre stays in place',
  );
  for (const [id, point] of Object.entries(beforeSpacing)) {
    if (id === ids.project) continue;
    const centre = beforeSpacing[ids.project];
    const before = Math.hypot(point.x - centre.x, point.y - centre.y);
    const after = Math.hypot(fixedPositions[id].x - centre.x, fixedPositions[id].y - centre.y);
    assert.ok(
      Math.abs(after / before - nextSpacing / previousSpacing) < 0.01,
      'Spacing changes actual node distances around the centre',
    );
  }
  assert.deepEqual(
    await page.evaluate(() => ({
      scale: knotLibrary.graph.network.getScale(),
      position: knotLibrary.graph.network.getViewPosition(),
    })),
    beforeCamera,
    'Changing spacing preserves zoom and camera position',
  );
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), false);
  assert.equal(await page.locator('#node-spacing-value').innerText(), `${nextSpacing}%`);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  await page.locator('#focused-graph').click();
  assert.deepEqual(
    await page.evaluate(() => knotLibrary.graph.network.getPositions()),
    fixedPositions,
  );
  return { nextSpacing, fixedPositions };
}

/** @param {LibrarySession} session @param {Awaited<ReturnType<typeof checkBranchSpacing>>} spacing */
async function checkSharedSpacing({ page, ids, folder }, spacing) {
  const { nextSpacing, fixedPositions } = spacing;
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  const pausedPositions = await livePositions(page);
  await page.locator('#node-spacing').focus();
  await page.locator('#node-spacing').press('ArrowRight');
  assert.notDeepEqual(
    await livePositions(page),
    pausedPositions,
    'Spacing also adjusts a paused Live network immediately',
  );
  assert.equal(await physics(page), 'paused');
  await page.locator('#focused-graph').click();
  assert.equal(Number(await page.locator('#node-spacing').inputValue()), nextSpacing + 10);
  const restored = await page.evaluate(() => knotLibrary.graph.network.getPositions());
  const centre = fixedPositions[ids.project];
  const neighbour = Object.keys(fixedPositions).find((id) => id !== ids.project);
  const priorDistance = Math.hypot(
    fixedPositions[neighbour].x - centre.x,
    fixedPositions[neighbour].y - centre.y,
  );
  const restoredDistance = Math.hypot(
    restored[neighbour].x - centre.x,
    restored[neighbour].y - centre.y,
  );
  assert.ok(
    Math.abs(restoredDistance / priorDistance - (nextSpacing + 10) / nextSpacing) < 0.01,
    'A cached Focused layout adopts the spacing changed in Live network',
  );
  await page.screenshot({ path: path.join(folder, 'focused-spacing.png') });
  return restored;
}

/** @param {LibrarySession} session @param {Awaited<ReturnType<typeof checkSharedSpacing>>} restored */
async function checkBranchMotion({ page }, restored) {
  assert.equal(await page.locator('#layout-toggle').innerText(), 'Live layout');
  const focusedIDs = await page.evaluate(() => knotLibrary.graph.visible.nodes.map((n) => n.id));
  await page.locator('#layout-toggle').click();
  assert.equal(await page.locator('#layout-toggle').innerText(), 'Pause layout');
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
  assert.deepEqual(
    await page.evaluate(() => knotLibrary.graph.visible.nodes.map((n) => n.id)),
    focusedIDs,
    'Animating Focused mode does not load the full network',
  );
  await page.waitForFunction(
    (before) =>
      Object.entries(knotLibrary.graph.network.getPositions()).some(
        ([id, point]) => Math.hypot(point.x - before[id].x, point.y - before[id].y) > 10,
      ),
    restored,
  );
  await page.locator('#node-spacing').focus();
  await page.locator('#node-spacing').press('ArrowRight');
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
  await page.locator('#hop-more').click();
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
  await page.locator('#hop-less').click();
  await page.locator('.graph-filters > summary').click();
  await page.locator('#note-links').uncheck();
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
  await page.locator('#note-links').check();
  await page.locator('.graph-filters > summary').click();
  await page.locator('#view-library').click();
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), false);
  await page.goBack();
  assert.equal(await page.locator('#focused-graph').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  assert.equal(await physics(page), 'paused', 'Live network retains its own paused setting');
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled),
    false,
    'Branch simulation stops while viewing Live network',
  );
  await page.locator('#focused-graph').click();
  assert.equal(await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled), true);
}

/** @param {LibrarySession} session */
async function checkPause({ page }) {
  await page.locator('#layout-toggle').click();
  const arranged = await page.evaluate(() => knotLibrary.graph.network.getPositions());
  // Observe a full 200 ms of display frames with the simulation paused.
  await page.evaluate(async () => {
    const until = performance.now() + 200;
    while (performance.now() < until) await new Promise(requestAnimationFrame);
  });
  assert.deepEqual(await page.evaluate(() => knotLibrary.graph.network.getPositions()), arranged);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  await page.locator('#focused-graph').click();
  const afterModeChange = await page.evaluate(() => knotLibrary.graph.network.getPositions());
  assert.deepEqual(Object.keys(afterModeChange).sort(), Object.keys(arranged).sort());
  // vis rounds a negative fraction to -0 and restores it as 0. Compare the
  // exact pixel coordinates using numeric equality, including both zeros.
  for (const [id, before] of Object.entries(arranged)) {
    const after = afterModeChange[id];
    assert.ok(
      after.x === before.x && after.y === before.y,
      'Paused record moved across layouts: ' + JSON.stringify({ id, before, after }),
    );
  }
}

/** @param {LibrarySession} session */
async function checkLayouts(session) {
  await checkNetworkFilters(session);
  await checkNetworkHistory(session);
  const spacing = await checkBranchSpacing(session);
  const restored = await checkSharedSpacing(session, spacing);
  await checkBranchMotion(session, restored);
  await checkPause(session);
}

/** @param {LibrarySession} session */
async function checkReducedMotion({ page, folder, ids }) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto(snapshot(folder, 'library'));
  assert.equal(await page.evaluate(() => knotLibrary.recents.length), 0);
  await page.locator('#live-tools').evaluate((el) => {
    el.setAttribute('open', '');
  });
  await page.locator('#full-graph').click();
  assert.equal(
    await physics(page),
    'paused',
    'Reduced motion keeps the live network paused until explicitly requested',
  );
  await page.evaluate(
    (id) => knotLibrary.navigate({ view: 'graph', id }, { focus: true }),
    ids.project,
  );
  assert.equal(await page.locator('#continuous-graph').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => knotLibrary.graph.network), null);
  await page.locator('#focused-graph').click();
  await page.locator('#layout-toggle').click();
  assert.equal(
    await page.evaluate(() => knotLibrary.graph.network.physics.options.enabled),
    true,
    'Reduced motion allows an explicit request to animate the focused graph',
  );
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  // Let the browser deliver the change event before switching back. Two
  // changes in one frame can coalesce even when matchMedia already reads false.
  await page.waitForFunction(() => !matchMedia('(prefers-reduced-motion: reduce)').matches);
  await nextPaint(page);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => !knotLibrary.graph.network.physics.options.enabled);
}

module.exports = { checkLayouts, checkReducedMotion };
