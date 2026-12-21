/* Inspect the actual map, including pointer, keyboard and history transitions. */
const assert = require('node:assert/strict');
const { nextPaint, snapshot } = require('./support.cjs');

/** @param {BrowserPage} page */
function controls(page) {
  const stage = page.locator('.map-stage');
  return {
    stage,
    current: stage.locator('[aria-current=true]'),
    distance: page.getByRole('combobox', { name: 'Show records around the selection' }),
    /** @param {string} id */
    record: (id) => stage.locator('[data-record="' + id + '"]'),
    pose: () => page.evaluate(() => knotLibrary.graph.getState().mapOpen),
    scope: () => page.evaluate(() => knotLibrary.graph.getState().mapFocus),
  };
}

/** @param {LibrarySession} session */
async function checkSelection({ page, folder, ids }) {
  const { stage, record, distance, scope, pose } = controls(page);
  await page.goto(snapshot(folder, 'demo'));
  const trial = record(ids.trial);
  await trial.waitFor();
  const opening = await pose();
  await trial.click();
  await page.mouse.move(0, 0);
  await nextPaint(page);
  assert.deepEqual((await pose()).camera, opening.camera);
  assert.equal(await distance.inputValue(), '');
  assert.match(await distance.getAttribute('title'), /9 of 14 records highlighted/);
  const labels = await stage.locator('.map-landmark').evaluateAll((items, id) => {
    const links = knotLibrary.index.eligible().adjacent.get(id);
    return items.map((el) => {
      const key = el.getAttribute('data-record');
      const near = key === id || links.some((e) => e.from === key || e.to === key);
      return { near, opacity: Number(getComputedStyle(el).opacity) };
    });
  }, ids.trial);
  assert.ok(labels.some((item) => !item.near));
  assert.ok(labels.every(({ near, opacity }) => (near ? opacity === 1 : opacity <= 0.12)));
  assert.ok(
    await stage.locator('.map-verb').evaluateAll((verbs, id) => {
      const links = knotLibrary.index.eligible().adjacent.get(id);
      return (
        verbs.length > 1 &&
        verbs.every((el) => links.some((e) => e.id === el.getAttribute('data-edge')))
      );
    }, ids.trial),
  );
  const background = stage.locator('.map-dim').first();
  await background.focus();
  await nextPaint(page);
  assert.equal(await background.evaluate((el) => getComputedStyle(el).opacity), '1');
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.trial);

  // A second root changes only the drawing. Keep the original note and URL.
  const address = page.url();
  const note = await page.locator('#graph-note').innerText();
  await record(ids.concept).click({ modifiers: ['Shift'] });
  assert.deepEqual((await scope()).extra, [ids.concept]);
  assert.match(await page.locator('.map-focus [role=status]').textContent(), /2 selected/);
  await distance.selectOption('0');
  assert.equal(await stage.locator('.map-landmark').count(), 2);
  assert.equal(await stage.locator('.map-added').getAttribute('data-record'), ids.concept);
  assert.match(
    await stage.locator('.map-added').evaluate((el) => el.ariaDescribedByElements[0].textContent),
    /Also selected/,
  );
  assert.equal(page.url(), address);
  assert.equal(await page.locator('#graph-note').innerText(), note);
  await record(ids.concept).press('Shift+Enter');
  assert.deepEqual((await scope()).extra, []);
  assert.equal(await stage.locator('.map-landmark').count(), 1);
  await stage.press('Escape');
  assert.equal(await distance.inputValue(), '');
  assert.deepEqual((await pose()).camera, opening.camera);
  await stage.click({ position: { x: 5, y: 5 } });
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), null);
  assert.equal(await distance.count(), 0);
  assert.deepEqual((await pose()).camera, opening.camera);
}

/** @param {LibrarySession} session */
async function checkReturn({ page, folder, ids }) {
  const { stage, current, distance, pose, scope } = controls(page);
  await page.goto(snapshot(folder, 'demo'));
  await stage.press('+');
  await stage.press('ArrowLeft');
  await nextPaint(page);
  const before = await pose();
  await current.press('Enter');
  assert.equal(await distance.inputValue(), '1');
  assert.notDeepEqual((await pose()).camera, before.camera);
  assert.ok(await current.evaluate((el) => document.activeElement === el));
  await distance.selectOption('2');
  assert.match(await distance.getAttribute('title'), /13 of 14 records shown/);
  const selected = await scope();
  const camera = (await pose()).camera;
  await stage.locator('.map-verb').filter({ hasText: 'Accepted' }).first().press('Enter');
  const inspector = page.locator('#active-relationship');
  const pin = await page.evaluate(() => {
    const id = knotLibrary.graph.getState().inspected;
    return knotLibrary.index.model.claims[id].evidence[0];
  });
  await inspector.getByRole('button', { name: 'Open pinned source' }).first().click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.revision), pin.revision);
  await page.goBack();
  assert.equal(await inspector.locator('blockquote').first().textContent(), pin.quote);
  await inspector.press('Escape');
  assert.deepEqual(await scope(), selected);
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await current.waitFor();
  assert.deepEqual((await pose()).camera, camera);
  assert.deepEqual(await scope(), selected);
  await page.locator('#whole-map').click();
  assert.equal(await distance.count(), 0);
  assert.equal(await current.getAttribute('data-record'), ids.project);
  await page.goBack();
  assert.deepEqual(await scope(), selected);
  assert.deepEqual((await pose()).camera, camera);
  await page.goForward();
  assert.equal(await distance.count(), 0);
  await page.goBack();
  await stage.press('Escape');
  assert.deepEqual((await pose()).camera, before.camera);
}

/** @param {LibrarySession} session */
async function checkLive({ page, folder, ids }) {
  const { stage, current, record, distance, pose } = controls(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(snapshot(folder, 'demo'));
  const tools = page.locator('#live-tools > summary');
  await tools.click();
  await page.locator('#full-graph').click();
  await tools.click();
  await record(ids.trial).click();
  const before = await pose();
  await current.click();
  assert.equal(await distance.inputValue(), '1');
  assert.equal(await stage.getAttribute('data-physics'), 'paused');
  assert.deepEqual((await pose()).live.positions, before.live.positions);
  assert.ok(await page.locator('#main-panel').evaluate((el) => el.scrollWidth <= el.clientWidth));
  await current.click();
  assert.equal(await distance.inputValue(), '');
  assert.deepEqual((await pose()).camera, before.camera);
  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  assert.match(await page.locator('#graph-status').innerText(), /hidden by filters/);
  assert.equal(await stage.locator('.map-landmark:not(.map-dim)').count(), 1);
  await page.locator('#clear-filters').click();
  assert.match(await distance.getAttribute('title'), /9 of 14 records highlighted/);
}

/** @param {LibrarySession} session */
async function checkGraphFocus(session) {
  const { page } = session;
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.setViewportSize({ width: 1440, height: 900 });
  await checkSelection(session);
  await checkReturn(session);
  await checkLive(session);
  await page.goto('about:blank');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  console.log('Graph highlighting, multiple roots, isolation, camera return and filtering passed.');
}

module.exports = { checkGraphFocus };
