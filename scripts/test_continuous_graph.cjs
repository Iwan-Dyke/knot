/* Exercise the default exploration path with real labels, history and keyboard
   focus. No dependency on a particular canvas engine or generated note ID. */
const assert = require('node:assert/strict');
const { nextPaint, snapshot } = require('./browser/support.cjs');

/** @typedef {ReturnType<typeof graphSession>} GraphSession */

/** @param {BrowserPage} page @param {string} folder @param {ExampleIds} ids */
function graphSession(page, folder, ids) {
  const url = snapshot(folder, 'demo');
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  const inspector = page.locator('#active-relationship');
  const preview = page.locator('#map-preview');
  const stage = page.locator('.map-stage');
  /** @param {string} id */
  const record = (id) => stage.locator('[data-record="' + id + '"]');
  const names = () =>
    stage.locator('.map-landmark').evaluateAll((els) => els.map((el) => el.dataset.record));
  async function checkBounds() {
    const issues = await stage.evaluate((container) => {
      const labels = [...container.querySelectorAll('a,button,.map-mark')];
      const frame = container.getBoundingClientRect(),
        errors = [];
      for (const [i, el] of labels.entries()) {
        const a = el.getBoundingClientRect();
        if (el.matches('a') && (a.width < 24 || a.height < 24))
          errors.push('Small name target ' + el.textContent);
        if (el.matches('a') && parseFloat(getComputedStyle(el).fontSize) < 14)
          errors.push('Small name text ' + el.textContent);
        if (
          a.left < frame.left ||
          a.top < frame.top ||
          a.right > frame.right ||
          a.bottom > frame.bottom
        )
          errors.push('Clipped ' + el.textContent);
        for (const other of labels.slice(i + 1)) {
          if (el.contains(other)) continue;
          const b = other.getBoundingClientRect();
          if (a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top)
            errors.push(el.textContent + ' overlaps ' + other.textContent);
        }
      }
      if (document.documentElement.scrollWidth > innerWidth) errors.push('Horizontal overflow');
      return errors;
    });
    assert.deepEqual(issues, []);
  }
  return { page, url, ids, camera, inspector, preview, stage, record, names, checkBounds };
}

/** @param {GraphSession} session @param {number} width */
async function checkInitialLabels({ page, url, ids, stage, record, checkBounds }, width) {
  await page.setViewportSize({ width, height: width === 1440 ? 900 : 844 });
  await page.goto(url);
  await nextPaint(page);
  assert.equal(await record(ids.project).getAttribute('aria-current'), 'true');
  assert.ok((await stage.locator('.map-landmark').count()) < 14);
  const action = record(ids.trial);
  assert.equal(await action.locator('.map-name').textContent(), 'Rainwater trial');
  assert.equal(await action.locator('small').innerText(), 'Action');
  assert.match(await action.getAttribute('aria-label'), /Rainwater trial.*Action/);
  if (width === 1440) {
    const note = record(ids.trial_note);
    assert.equal(await note.locator('.map-name').textContent(), 'Rainwater trial');
    assert.equal(await note.locator('small').innerText(), 'Note · Hypothesis');
    assert.match(await note.getAttribute('aria-label'), /Rainwater trial.*Note.*Hypothesis/);
    assert.notEqual(await note.getAttribute('href'), await action.getAttribute('href'));
  }
  await checkBounds();
}

/** @param {GraphSession} session */
async function checkSeparateClaims({ page, ids, stage, preview, inspector }) {
  // Both assertions cite the same passage, with independent review states.
  const claims = await page.evaluate(
    ({ project, concept }) =>
      knotLibrary.index.edges.filter((e) => e.from === project && e.to === concept),
    ids,
  );
  assert.equal(claims.length, 2);
  const quotes = new Set();
  for (const edge of claims) {
    const arrow = stage.locator('[data-edge="' + edge.id + '"]');
    assert.ok((await arrow.innerText()).includes(edge.status));
    await arrow.focus();
    await nextPaint(page);
    const endpoints = await stage
      .locator('.map-endpoint')
      .evaluateAll((links) => links.map((link) => link.dataset.record));
    assert.deepEqual(endpoints.sort(), [edge.from, edge.to].sort());
    const expected = await page.evaluate((id) => knotLibrary.index.model.claims[id], edge.id);
    assert.equal(
      await preview.locator('blockquote').textContent({ timeout: 2000 }),
      expected.evidence[0].quote,
    );
    assert.ok((await preview.innerText()).includes(expected.rationale));
    assert.ok((await preview.innerText()).includes(edge.status + ' · ' + edge.origin));
    quotes.add(expected.evidence[0].quote);
    await arrow.press('Enter');
    assert.equal(
      await inspector.locator('blockquote').first().textContent(),
      expected.evidence[0].quote,
    );
    assert.equal(await page.evaluate(() => knotLibrary.graph.getState().inspected), edge.id);
    if (edge.status === 'Accepted') await inspector.press('Escape');
    else await inspector.getByRole('button', { name: 'Clear selection' }).click();
    assert.equal(
      await page.evaluate(() => document.activeElement.getAttribute('data-edge')),
      edge.id,
    );
  }
  assert.equal(quotes.size, 1);
  await page.keyboard.press('Escape');
  await nextPaint(page);
  assert.equal(await stage.locator('.map-endpoint').count(), 0);
}

/** @param {GraphSession} session */
async function checkPointerZoom({ page, ids, record, camera, preview, names, checkBounds }) {
  await record(ids.trial).hover();
  assert.match(await preview.innerText(), /proposed Rainwater trial/);
  const home = await camera();
  const before = await record(ids.trial).boundingBox(),
    known = await names();
  const original = page.url();
  await page.mouse.wheel(0, -110);
  await page.waitForFunction(
    (r) => knotLibrary.graph.getState().mapOpen.camera.radius < r,
    home.radius,
  );
  await nextPaint(page);
  const after = await record(ids.trial).boundingBox(),
    revealed = await names();
  assert.ok(
    after && Math.hypot(after.x - before.x, after.y - before.y) < 6,
    'The wheel target stays under the pointer',
  );
  assert.equal(page.url(), original);
  assert.ok(
    revealed.some((id) => !known.includes(id)),
    'Zoom reveals local detail without clicking',
  );
  await checkBounds();
  const zoomed = await camera();
  // A single notch can leave the pointer inside a slowly drifting label.
  // Keep it fixed across a longer gesture and a reversal, without re-hovering.
  for (const delta of [-110, -110, -110, -110, 110, 110, 110, 110]) {
    const radius = (await camera()).radius;
    await page.mouse.wheel(0, delta);
    await page.waitForFunction(
      (r) => knotLibrary.graph.getState().mapOpen.camera.radius !== r,
      radius,
    );
    await nextPaint(page);
    const box = await record(ids.trial).boundingBox();
    assert.ok(
      box && Math.hypot(box.x - before.x, box.y - before.y) < 3,
      'Repeated zoom keeps the same name under the pointer',
    );
    await checkBounds();
  }
  const settled = await camera();
  assert.ok(Math.abs(zoomed.radius - settled.radius) < 1e-6);
  return settled;
}

/** @param {GraphSession} session @param {Awaited<ReturnType<typeof checkPointerZoom>>} settled */
async function checkTrail({ page, ids, names, record, camera, checkBounds }, settled) {
  const retained = await names();
  await record(ids.trial).click();
  assert.deepEqual(await camera(), settled);
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.trial);
  assert.match(await page.locator('#graph-trail').innerText(), /Community garden project/);
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'graph');
  assert.deepEqual(await camera(), settled);
  assert.equal(await record(ids.trial).getAttribute('aria-current'), 'true');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'view-idle');
  await page.locator('#graph-trail button').last().click();
  await page.waitForFunction((id) => knotLibrary.selection.id === id, ids.project);
  assert.deepEqual(await camera(), settled);
  assert.deepEqual(new Set(await names()), new Set(retained));
  await page.locator('#whole-map').click();
  assert.deepEqual(await camera(), { x: 0, y: 0, radius: 1 });
  await checkBounds();
  await page.goBack();
  assert.deepEqual(await camera(), settled);
  await page.goForward();
  assert.equal((await camera()).radius, 1);
}

/** @param {GraphSession} session */
async function checkPinchZoom({ page, stage, camera, record, ids, url }) {
  if (page.context().browser().browserType().name() !== 'chromium') return;
  // Send two real touch contacts through Chromium, including over a label.
  const session = await page.context().newCDPSession(page);
  try {
    await session.send('Emulation.setTouchEmulationEnabled', {
      enabled: true,
      maxTouchPoints: 2,
    });
    const box = await stage.boundingBox(),
      x = box.x + box.width / 2,
      y = box.y + box.height / 2;
    /** @param {'touchStart'|'touchMove'|'touchEnd'} type @param {number} d */
    const touch = (type, d) =>
      session.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: d
          ? [
              { id: 1, x: x - d, y },
              { id: 2, x: x + d, y },
            ]
          : [],
      });
    await touch('touchStart', 30);
    await touch('touchMove', 55);
    await touch('touchEnd', 0);
    await nextPaint(page);
    assert.ok((await camera()).radius < 0.7);
    assert.equal(await page.evaluate(() => knotLibrary.selection.map), 'all');

    // A tap that navigates must not send another click to the new record.
    await page.goto('about:blank');
    await page.goto(url);
    /** @param {string} id */
    async function press(id) {
      await record(id).waitFor();
      const { x, y, width, height } = await record(id).boundingBox();
      await session.send('Input.dispatchTouchEvent', {
        type: 'touchStart',
        touchPoints: [{ id: 1, x: x + width / 2, y: y + height / 2 }],
      });
    }
    const focus = () => page.evaluate(() => knotLibrary.graph.getState().mapFocus);
    await press(ids.trial);
    await touch('touchEnd', 0);
    await nextPaint(page);
    assert.deepEqual(await focus(), { id: ids.trial, extra: [], hops: null });
    await press(ids.concept);
    await page.waitForFunction(() => knotLibrary.graph.getState().mapFocus.extra.length === 1);
    await touch('touchEnd', 0);
    await nextPaint(page);
    assert.deepEqual((await focus()).extra, [ids.concept]);
    await press(ids.trial);
    await touch('touchEnd', 0);
    await nextPaint(page);
    assert.equal((await focus()).hops, 1);
  } finally {
    try {
      await session.send('Emulation.setTouchEmulationEnabled', { enabled: false });
    } finally {
      await session.detach();
    }
  }
}

/** @param {GraphSession} session */
async function checkDeepLinks({ page, ids, url, record, preview, stage, camera }) {
  await page.goto(url + '#view=graph&id=' + encodeURIComponent(ids.trial_note));
  assert.equal(await record(ids.trial_note).getAttribute('aria-current'), 'true');
  assert.equal(await record(ids.trial_note).locator('small').innerText(), 'Note · Hypothesis');
  assert.ok((await preview.innerText()).includes('Rainwater trial'));
  // Firefox may open a duplicate fragment without a state or hashchange.
  await stage.press('+');
  await nextPaint(page);
  const noteCamera = await camera();
  await page.evaluate(() => history.replaceState(null, '', location.href));
  await page.locator('#view-idle').click();
  await page.goBack();
  await page.waitForFunction(() => knotLibrary.selection.view === 'graph');
  assert.deepEqual(await camera(), noteCamera);
  assert.equal(await record(ids.trial_note).getAttribute('aria-current'), 'true');
  await page.goto(url + '#view=graph&map=all');
  assert.equal(await stage.isVisible(), true);
  assert.equal((await camera()).radius, 1);
}

/** @param {GraphSession} session */
async function checkIsolatedLabel({ page, ids, url, record }) {
  // A line disappearing behind this note's name looks like a connection
  // to it. Nothing on the drawing surface should cross its label.
  await page.goto(url + '#view=graph&id=' + encodeURIComponent(ids.isolated));
  await nextPaint(page);
  assert.match(await page.locator('#graph-status').innerText(), /No saved connections/);
  const crossed = await record(ids.isolated).evaluate((label) => {
    const canvas = label.parentElement.querySelector('canvas.map-detail');
    if (!(canvas instanceof HTMLCanvasElement)) throw new Error('Missing detail canvas');
    const bounds = canvas.getBoundingClientRect(),
      box = label.getBoundingClientRect();
    const scale = canvas.width / bounds.width;
    const image = canvas
      .getContext('2d')
      .getImageData(
        (box.left - bounds.left + 2) * scale,
        (box.top - bounds.top + 2) * scale,
        (box.width - 4) * scale,
        (box.height - 4) * scale,
      );
    return image.data.some((value, i) => i % 4 === 3 && value > 0);
  });
  assert.equal(crossed, false, 'An unrelated arrow crosses the isolated note');
  await page.goto('about:blank');
}

/**
 * @param {BrowserPage} page
 * @param {string} folder
 * @param {ExampleIds} ids
 */
module.exports = async function checkContinuousGraph(page, folder, ids) {
  const session = graphSession(page, folder, ids);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const width of [1440, 390]) {
    await checkInitialLabels(session, width);
    await checkSeparateClaims(session);
    const settled = await checkPointerZoom(session);
    await checkTrail(session, settled);
    if (width === 390) await checkPinchZoom(session);
    await checkDeepLinks(session);
    await checkIsolatedLabel(session);
  }
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  console.log(
    'Continuous graph, separate claims, pointer zoom, trail, deep links and Idle return passed.',
  );
};
