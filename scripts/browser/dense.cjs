const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

/** @param {LibrarySession} session */
async function buildDenseNetwork({ page, folder }) {
  // A browser-only projection fixture, never an authoritative knowledge dataset.
  const model = await page.evaluate(() => structuredClone(knotLibrary.index.model));
  delete model.initial_record;
  const entity = Object.values(model.entities)[0],
    claim = Object.values(model.claims)[0];
  model.notes = {};
  model.entities = {};
  model.claims = {};
  model.relations = [];
  model.sources = {};
  model.bodies = {};
  model.historical_claims = {};
  model.reviews = [];
  model.themes = [];
  model.manifest.counts = { notes: 0, entities: 121, claims: 120 };
  model.manifest.fingerprint = 'synthetic-dense-focused-layout';
  model.manifest.history = 'Synthetic layout fixture';
  model.manifest.boundary = 'Browser test projection; not an authoritative knowledge dataset';
  const root = 'urn:example:dense:0';
  for (let i = 0; i <= 120; i++) {
    const id = `urn:example:dense:${i}`,
      title = `Synthetic connected project ${i}`;
    model.entities[id] = { ...entity, id, title, aliases: [], themes: [], typing: [] };
    if (!i) continue;
    const relation = `urn:example:dense:claim:${i}`;
    model.claims[relation] = {
      ...claim,
      id: relation,
      subject: { id: root, label: 'Synthetic connected project 0' },
      object: { id, label: title, literal: false },
      evidence: [],
      evidence_accounts: [],
      themes: [],
    };
    model.relations.push({
      id: relation,
      from: root,
      to: id,
      kind: 'claim',
      label: 'relatedTo',
      status: claim.status,
      origin: claim.origin,
      knowledge_kind: claim.kind,
      themes: [],
    });
  }
  const html = await fs.readFile(path.join(folder, 'library.html'), 'utf8');
  const output = path.join(folder, 'dense.html');
  await fs.writeFile(
    output,
    html.replace(
      /(<script id="library-data" type="application\/json">)[\s\S]*?(<\/script>)/,
      (_, start, end) => start + JSON.stringify(model).replace(/</g, '\\u003c') + end,
    ),
  );
  await page.goto(pathToFileURL(output).href);
  return root;
}

/** @param {LibrarySession} session @param {string} root */
async function checkBranchDisclosure({ page }, root) {
  await page.evaluate((id) => knotLibrary.navigate({ view: 'graph', id }, { focus: true }), root);
  await page.locator('#live-tools > summary').click();
  await page.locator('#focused-graph').click();
  const shown = () => page.evaluate(() => knotLibrary.graph.visible.nodes.length);
  assert.equal(await shown(), 11);
  await page.locator('#show-neighbours').click();
  assert.equal(await shown(), 19);
  const list = page.locator('#connection-list');
  await list.getByRole('button', { name: 'Next' }).click();
  const include = list.getByRole('button', { name: 'Include' }).first();
  await include.focus();
  await page.keyboard.press('Enter');
  assert.equal(
    await page.evaluate(() => document.activeElement.getAttribute('data-action')),
    'branch',
  );
  assert.ok(await list.getByText('101–120 of 120').isVisible());
  const outside = list
    .locator('.connection')
    .filter({ has: page.getByRole('button', { name: 'Include' }) })
    .first();
  const chosen = await outside.getAttribute('data-edge');
  await outside.getByRole('button', { name: 'Inspect' }).click();
  assert.ok(
    await page.evaluate(
      (id) => knotLibrary.graph.network.body.data.edges.get(id)?.width === 4,
      chosen,
    ),
  );
  await page.getByRole('button', { name: 'Clear selection' }).click();
  assert.equal(
    await page.evaluate(() =>
      document.activeElement.closest('.connection')?.getAttribute('data-edge'),
    ),
    chosen,
  );
}

/** @param {LibrarySession} session */
async function previewOverview({ page }) {
  await page.locator('#live-tools > summary').click();
  await page.locator('#whole-map').click();
  const map = page.locator('#network-map');
  assert.match(await map.locator('.map-summary').innerText(), /121 records · 120 connections/);
  const overview = page.url();
  const firstLabel = map.locator('.map-landmark').first();
  await firstLabel.hover();
  await page.waitForFunction(() =>
    document.querySelector('.map-preview').textContent.includes('connection'),
  );
  assert.equal(page.url(), overview, 'Previewing neighbours never navigates');
  await page.mouse.move(1, 1);
  return overview;
}

/** @param {LibrarySession} session @param {string} overview */
async function checkWheelMotion({ page }, overview) {
  const map = page.locator('#network-map');
  const stage = map.locator('.map-stage');
  // A burst of input must share a display frame and stop painting once settled.
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  const sampleWheel = () =>
    stage.evaluate(async (s) => {
      const ctx = /** @type {HTMLCanvasElement} */ (
          s.querySelector('canvas.map-detail')
        ).getContext('2d'),
        clear = ctx.clearRect;
      let paints = 0;
      ctx.clearRect = function (...args) {
        paints++;
        return clear.apply(this, args);
      };
      try {
        const r = s.getBoundingClientRect();
        for (let i = 0; i < 8; i++)
          s.dispatchEvent(
            new WheelEvent('wheel', {
              deltaY: -10,
              clientX: r.x + r.width / 2,
              clientY: r.y + r.height / 2,
              cancelable: true,
            }),
          );
        const sync = paints;
        await new Promise(requestAnimationFrame);
        const first = paints;
        await new Promise((resolve) => setTimeout(resolve, 750));
        const settled = paints;
        await new Promise((resolve) => setTimeout(resolve, 100));
        return { sync, first, settled, final: paints };
      } finally {
        ctx.clearRect = clear;
      }
    });
  const motion = await sampleWheel();
  assert.equal(page.url(), overview, 'Live zoom reveals detail without changing the route');
  assert.equal(motion.sync, 0);
  assert.equal(motion.first, 1);
  assert.ok(motion.settled > motion.first, 'Normal wheel input eases across frames');
  assert.equal(motion.final, motion.settled);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const reduced = await sampleWheel();
  assert.deepEqual(
    reduced,
    { sync: 0, first: 1, settled: 1, final: 1 },
    'Reduced motion applies the whole gesture in one frame',
  );
}

/** @param {LibrarySession} session @param {string} overview */
async function checkZoomDetail({ page }, overview) {
  const stage = page.locator('.map-stage');
  await page.locator('#whole-map').click();
  const home = await page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  // Compare the visible shapes, including squares, in overview coordinates.
  // A change in total alone cannot tell a new name from one leaving the frame.
  const drawn = () =>
    stage.evaluate(async (s) => {
      await new Promise(requestAnimationFrame);
      const bounds = s.getBoundingClientRect();
      return [...s.querySelectorAll('.map-mark')].map((mark) => {
        const box = mark.getBoundingClientRect();
        return {
          id: mark.closest('a').dataset.record,
          x: box.left + box.width / 2 - bounds.left - s.clientWidth / 2,
          y: box.top + box.height / 2 - bounds.top - s.clientHeight / 2,
        };
      });
    });
  const before = await drawn();
  await page.locator('#map-zoom').getByRole('button', { name: 'Zoom in' }).click();
  assert.equal(page.url(), overview);
  const after = await drawn();
  const radius = (await camera()).radius;
  assert.equal(page.url(), overview);
  assert.match(await page.locator('.map-count').innerText(), /115%/);
  const previous = new Map(before.map((point) => [point.id, point]));
  const retained = after.filter(({ id }) => previous.has(id));
  assert.ok(retained.length > 0, 'Zoom keeps existing landmarks');
  for (const { id, x, y } of retained) {
    const point = previous.get(id);
    assert.ok(
      Math.hypot(x * radius - point.x, y * radius - point.y) < 0.5,
      'Changing the label position must not move its mark',
    );
  }
  assert.ok(
    after.some(
      ({ id, x, y }) =>
        !previous.has(id) &&
        before.every((point) => Math.hypot(x * radius - point.x, y * radius - point.y) > 0.5),
    ),
    'Zoom reveals previously crowded records at stable world coordinates',
  );
  return home;
}

/** @param {LibrarySession} session @param {string} overview @param {Awaited<ReturnType<typeof checkZoomDetail>>} home */
async function checkMapNavigation({ page, folder }, overview, home) {
  const list = page.locator('#connection-list');
  const map = page.locator('#network-map');
  const stage = map.locator('.map-stage');
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  await stage.focus();
  await page.keyboard.press('ArrowRight');
  assert.ok((await camera()).x > home.x);
  await page.keyboard.press('Home');
  assert.deepEqual(await camera(), home);
  const bounds = await stage.boundingBox();
  await page.mouse.move(bounds.x + bounds.width * 0.6, bounds.y + bounds.height / 2);
  await page.mouse.wheel(0, -160);
  await page.waitForFunction(() => knotLibrary.graph.getState().mapOpen.camera.radius < 1);
  assert.ok((await camera()).x > home.x, 'Wheel zoom follows the pointer');
  await page.locator('#whole-map').click();
  await map.locator('.map-landmark').first().click();
  assert.deepEqual(await camera(), home, 'Selecting a visible mark does not force a zoom');
  assert.notEqual(page.url(), overview);
  await page.goBack();
  assert.equal(page.url(), overview);
  assert.ok(await map.locator('.map-landmark:focus').count());
  await page.locator('#knowledge-search').fill('Synthetic connected project 119');
  const result = page.locator('#search-results .record-choice').first();
  await result.click();
  assert.ok(await map.locator('.map-landmark[aria-current=true]').isVisible());
  assert.equal(await page.locator('#network-map').isVisible(), true);
  assert.equal(await page.evaluate(() => knotLibrary.selection.map), undefined);
  await list.getByRole('button', { name: 'Inspect' }).first().click();
  assert.ok(await page.locator('#active-relationship').isVisible());
  await page.goBack();
  assert.ok(await map.locator('.map-landmark[aria-current=true]').isVisible());
  assert.equal(page.url(), overview);
  await page.screenshot({ path: path.join(folder, 'whole-map.png') });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
}

/** @param {LibrarySession} session */
async function checkDenseFocus(session) {
  const root = await buildDenseNetwork(session);
  await checkBranchDisclosure(session, root);
  const overview = await previewOverview(session);
  await checkWheelMotion(session, overview);
  const home = await checkZoomDetail(session, overview);
  await checkMapNavigation(session, overview, home);
  console.log('Dense branch disclosure, map landmarks, accessible inspection and history passed.');
}

module.exports = { checkDenseFocus };
