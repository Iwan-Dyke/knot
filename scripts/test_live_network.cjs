/* Exercise the moving layout independently of Branch layout and Idle. */
const assert = require('node:assert/strict');
const { nextPaint, snapshot } = require('./browser/support.cjs');
const { blockAcceleration } = require('./browser/fallback.cjs');
const { fixture } = require('./browser/fixtures.cjs');

/** @typedef {ReturnType<typeof liveSession>} LiveSession */

/** @param {BrowserPage} page @param {string} folder @param {ExampleIds} ids */
function liveSession(page, folder, ids) {
  page.on('dialog', (dialog) => dialog.accept());
  page.setDefaultTimeout(8000);
  /** @param {string} name */
  const file = (name) => snapshot(folder, name);
  const stage = page.locator('.map-stage');
  const tools = page.locator('#live-tools > summary');
  const toggle = page.locator('#layout-toggle');
  const state = () =>
    page.evaluate(() => {
      const { camera, live } = knotLibrary.graph.getState().mapOpen;
      return { camera, positions: Array.from(live.positions) };
    });
  async function open() {
    await stage.waitFor();
    await tools.click();
    await page.locator('#full-graph').click();
    await tools.click();
    await stage.locator('.map-landmark').first().waitFor();
    assert.equal(await page.locator('#continuous-graph').getAttribute('aria-pressed'), 'false');
    assert.ok(await toggle.isVisible());
  }
  const moreFrames = async () => {
    const n = await page.evaluate(() => probe.replies);
    await page.waitForFunction((n) => probe.replies >= n + 5, n);
  };
  const current = stage.locator('[aria-current="true"]');

  return { page, folder, ids, file, stage, tools, toggle, state, open, moreFrames, current };
}

/** @param {BrowserPage} page */
async function observeSimulation(page) {
  // Count actual worker replies, numeric inputs, draw calls and terminations.
  await page.addInitScript(() => {
    window.probe = {
      workers: 0,
      starts: 0,
      guides: 0,
      replies: 0,
      frames: [],
      pending: 0,
      maxPending: 0,
    };
    window.Worker = class extends Worker {
      /** @param {string|URL} url @param {WorkerOptions} [options] */
      constructor(url, options) {
        super(url, options);
        if (options?.name === 'KNOT cluster guides') probe.guides++;
        this.addEventListener('message', ({ data }) => {
          if (data.regions) window.layout = data;
          if (!this.live) return;
          probe.replies++;
          probe.pending--;
          probe.output = data.output.length;
        });
      }
      /**
       * @override
       * @param {SimulationInput | SimulationStep} data
       * @param {Transferable[] | StructuredSerializeOptions} [transfer]
       */
      postMessage(data, transfer) {
        if ('links' in data) {
          this.live = true;
          probe.starts++;
          probe.workers++;
          probe.fields = Object.keys(data).sort();
          probe.aspect = data.aspect;
          probe.seeds = Array.from(data.seeds);
          probe.openingStep = data.openingStep;
          probe.nodes = data.positions.length / 2;
          probe.edges = data.links.length / 2;
        } else if (this.live) {
          probe.maxPending = Math.max(probe.maxPending, ++probe.pending);
        }
        super.postMessage(data, Array.isArray(transfer) ? { transfer } : transfer);
      }
      /** @override */
      terminate() {
        if (this.live) {
          probe.workers--;
          probe.pending = 0;
        }
        super.terminate();
      }
    };
    for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
      if (!type) continue;
      const draw = type.prototype.drawArrays;
      /** @param {number} mode @param {number} start @param {number} count */
      type.prototype.drawArrays = function (mode, start, count) {
        if (mode === this.POINTS && window.knotLibrary?.graph.full) probe.frames.push(count);
        return draw.call(this, mode, start, count);
      };
    }
  });
}

/** @param {LiveSession} session */
async function checkWorkerMotion({ page, file, open, stage, state, moreFrames, current }) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(file('demo'));
  await open();
  await page.waitForFunction(() => probe.replies >= 4);
  await stage.press('+');
  const first = await state();
  await moreFrames();
  const moved = await state();
  assert.notDeepEqual(moved.positions, first.positions);
  for (const [i, axis] of /** @type {const} */ (['x', 'y']).entries()) {
    assert.ok(
      Math.abs(
        moved.positions[i] - moved.camera[axis] - (first.positions[i] - first.camera[axis]),
      ) < 1e-6,
      'Zoom tracks the moving selection',
    );
  }
  const stats = await page.evaluate(() => window.probe);
  assert.deepEqual(stats.fields, ['aspect', 'links', 'openingStep', 'positions', 'seeds']);
  assert.ok(Number.isFinite(stats.aspect) && stats.aspect > 1);
  assert.equal(stats.seeds.length, stats.output);
  assert.ok(stats.seeds.every(Number.isFinite));
  assert.equal(stats.openingStep, 0);
  assert.equal(stats.nodes, 14);
  assert.equal(stats.edges, 34);
  assert.equal(stats.output, 28);
  assert.equal(stats.maxPending, 1);
  assert.equal(await page.evaluate(() => knotLibrary.graph.network), null);
  await current.press('Enter');
  const prior = await page.evaluate(() => knotLibrary.graph.getState().mapOpen.beforeFocus.camera);
  await moreFrames();
  assert.equal(await page.locator('.map-focus select').inputValue(), '1');
  assert.notDeepEqual((await state()).positions, moved.positions);
  await stage.press('Escape');
  assert.equal(
    await page.evaluate(() => probe.starts),
    stats.starts,
    'Isolation keeps the same solver',
  );
  assert.deepEqual((await state()).camera, prior);
}

/** @param {LiveSession} session */
async function checkVisibilityAndPause({ page, state, toggle }) {
  const seeds = await page.evaluate(() => probe.seeds);
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  const hidden = await state();
  await nextPaint(page);
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  assert.deepEqual(await state(), hidden);
  await page.evaluate(() => {
    Reflect.deleteProperty(document, 'hidden');
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.waitForFunction(() => probe.workers === 1);
  assert.deepEqual(
    await page.evaluate(() => probe.seeds),
    seeds,
    'Resume keeps the original seeds',
  );
  assert.ok(await page.evaluate(() => probe.openingStep > 0), 'Resume skips the opening steps');
  await toggle.click();
  const paused = await state();
  await nextPaint(page);
  assert.deepEqual(await state(), paused);
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  return paused;
}

/** @param {LiveSession} session @param {Awaited<ReturnType<typeof checkVisibilityAndPause>>} paused */
async function dragPausedRecord({ page, current, state }, paused) {
  // Dragging a name moves just its point when paused, without panning
  // the map, following the link or changing the browser history.
  const box = await current.boundingBox();
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2;
  const history = await page.evaluate(() => window.history.length);
  await page.mouse.move(x, y);
  await page.mouse.down();
  // Pointer down stops any remaining camera easing at the painted frame.
  const grabbed = await state();
  await page.mouse.move(x + 90, y - 55, { steps: 8 });
  await page.mouse.up();
  await nextPaint(page);
  const dragged = await state();
  assert.deepEqual(dragged.camera, grabbed.camera);
  assert.equal(dragged.positions.filter((v, i) => v !== paused.positions[i]).length, 2);
  assert.equal(await page.evaluate(() => window.history.length), history);
  return dragged;
}

/** @param {LiveSession} session @param {Awaited<ReturnType<typeof dragPausedRecord>>} dragged */
async function dragAfterSettling({ page, toggle, state, current, moreFrames }, dragged) {
  await toggle.click();
  await page.waitForFunction(() => probe.workers === 1);
  await page.waitForFunction(
    (positions) =>
      knotLibrary.graph
        .getState()
        .mapOpen.live.positions.some((v, i) => i >= 2 && v !== positions[i]),
    dragged.positions,
  );
  await page.locator('.map-stage[data-physics="settled"]').waitFor();
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  const rest = await state();
  const name = await current.boundingBox();
  await page.mouse.move(name.x + name.width / 2, name.y + name.height / 2);
  await page.mouse.down();
  await page.mouse.move(name.x - 110, name.y + 85, { steps: 6 });
  const held = await state();
  await moreFrames();
  const pulled = await state();
  assert.notDeepEqual(held.positions.slice(0, 2), rest.positions.slice(0, 2));
  assert.deepEqual(pulled.positions.slice(0, 2), held.positions.slice(0, 2));
  assert.notDeepEqual(pulled.positions.slice(2), rest.positions.slice(2));
  assert.deepEqual(pulled.camera, rest.camera);
  await page.mouse.up();
  await moreFrames();
  assert.notDeepEqual((await state()).positions.slice(0, 2), held.positions.slice(0, 2));
}

/** @param {LiveSession} session */
async function checkMotionPreference({ page, stage, tools }) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.locator('.map-stage[data-physics="paused"]').waitFor();
  await tools.click();
  await page.locator('#continuous-graph').click();
  assert.equal(await stage.getAttribute('data-physics'), null);
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  await tools.click();
}

/** @param {LiveSession} session @param {number} width */
async function checkZoomHistory({ page, file, open, stage, state }, width) {
  await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
  await page.goto('about:blank');
  await page.goto(file('demo'));
  await open();
  assert.equal(await stage.getAttribute('data-physics'), 'paused');
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  const before = await state();
  const names = () =>
    stage.locator('.map-landmark').evaluateAll((els) => els.map((el) => el.dataset.record));
  const original = await names();
  await stage.press('+');
  await nextPaint(page);
  const zoomed = await state();
  assert.ok(zoomed.camera.radius < before.camera.radius);
  assert.deepEqual(zoomed.positions, before.positions);
  assert.ok(
    (await names()).some((id) => !original.includes(id)),
    'Zoom reveals more names',
  );
  await page.locator('#whole-map').click();
  assert.equal((await state()).camera.radius, 1);
  await page.goBack();
  assert.deepEqual(await state(), zoomed);
  await page.goForward();
  assert.equal(await page.evaluate(() => knotLibrary.graph.full), true);
  await page.goBack();
  await stage.press('Home');
  await nextPaint(page);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
}

/** @param {LiveSession} session */
async function checkEvidenceReturn({ page, ids, current, stage, state }) {
  const arrow = stage.locator('.map-verb').filter({ hasText: 'Accepted' }).first();
  await arrow.press('Enter');
  const edge = await page.evaluate(() => knotLibrary.graph.getState().inspected);
  const pose = await state();
  const inspector = page.locator('#active-relationship');
  const pin = await page.evaluate((id) => knotLibrary.index.model.claims[id].evidence[0], edge);
  assert.equal(await inspector.locator('blockquote').first().textContent(), pin.quote);
  await inspector.getByRole('button', { name: 'Open pinned source' }).first().click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.revision), pin.revision);
  await page.goBack();
  assert.equal(await page.evaluate(() => knotLibrary.graph.getState().inspected), edge);
  assert.deepEqual(await state(), pose);
  await inspector.press('Escape');
  assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-edge')), edge);
  await page.locator('#view-idle').click();
  assert.equal(await page.evaluate(() => knotLibrary.idle.state.running), false);
  await page.locator('#idle-toggle').click();
  assert.equal(await page.evaluate(() => knotLibrary.idle.state.running), true);
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'graph');
  assert.deepEqual(await state(), pose);
  assert.equal(await current.getAttribute('data-record'), ids.project);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'view-idle');
  await stage.locator('[data-record="' + ids.trial + '"]').click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.trial);
}

/** @param {LiveSession} session */
async function checkFilterRecovery({ page, file, open, stage, state, tools }) {
  await page.goto(file('library'));
  await open();
  await tools.click();
  const guides = page.locator('#cluster-guides');
  await guides.check();
  await tools.click();
  const hub = stage.locator('[aria-description*="Cluster hub"]').first();
  await hub.waitFor();
  await stage.press('+');
  const all = await state();
  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  await page.locator('#claim-origin').selectOption('Inferred');
  assert.equal(await stage.count(), 0);
  assert.match(await page.locator('#map-contents').innerText(), /No records match/);
  await page.locator('#clear-filters').click();
  assert.deepEqual(await state(), all);
  await hub.waitFor();
  assert.equal(await page.evaluate(() => probe.guides), 3, 'Recompute from the eligible edges');
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await hub.waitFor();
  assert.equal(await guides.isChecked(), true);
  assert.deepEqual(await state(), all);
}

/** @param {LiveSession} session */
async function checkSettledNames({ page, file, stage, state, open, ids }) {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(file('demo'));
  await open();
  await page.locator('.map-stage[data-physics="settled"]').waitFor();
  await nextPaint(page);
  for (const status of ['Accepted', 'Unreviewed'])
    assert.ok(await stage.locator('.map-verb').filter({ hasText: status }).isVisible());
  const obscured = await stage.evaluate((el) => {
    const { camera, live } = knotLibrary.graph.getState().mapOpen;
    const { left, top } = el.getBoundingClientRect();
    const frame = LibraryMapLayout.view(el.clientWidth, el.clientHeight, camera, layout, new Map());
    return layout.regions.get('all').ids.filter((id, rank) => {
      const mark = frame.project({ x: live.positions[rank * 2], y: live.positions[rank * 2 + 1] });
      const hit = document.elementFromPoint(left + mark.x, top + mark.y);
      return hit !== el && hit?.closest('a')?.dataset.record !== id;
    });
  });
  assert.deepEqual(obscured, [], 'Neither a name nor a verb covers another record');
  // A narrow overview may have room for just one of the two namesakes.
  const trial = stage.locator('.map-landmark').filter({ hasText: 'Rainwater trial' }).first();
  const id = await trial.getAttribute('data-record');
  assert.ok(id === ids.trial || id === ids.trial_note);
  const type = id === ids.trial ? 'Action' : 'Note · Hypothesis';
  assert.equal(await trial.locator('small').innerText(), type);
  const pose = await state();
  await trial.locator('.map-mark').click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), id);
  assert.deepEqual(await state(), pose);
}

/** @param {LiveSession} session @param {number} width */
async function checkClusterFit(session, width) {
  const { page, file, stage, state, open, tools } = session;
  await page.setViewportSize({ width, height: width < 600 ? 800 : 900 });
  await page.goto(file('clusters'));
  await stage.locator('.map-landmark').first().waitFor();
  await stage.press('+');
  // The camera target changes before its first zoomed labels are painted.
  await page.waitForFunction(() => knotLibrary.graph.getState().mapOpen.layout?.level === 1);
  const map = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen);
  const original = await map();
  assert.ok(original.camera.radius < 1);
  await open();
  await page.mouse.move(1, 1);
  await page.waitForFunction(() => probe.replies >= 2);
  const opening = await state();
  await page.locator('.map-stage[data-physics="settled"]').waitFor({ timeout: 15000 });
  const settled = await state();
  assert.equal(settled.positions.length, 127 * 2);
  assert.notDeepEqual(settled.positions, opening.positions);
  assert.deepEqual(settled.camera, opening.camera);
  assert.equal(settled.camera.radius, 1);
  assert.ok(settled.positions.every((v) => Math.abs(v) < 1 / 0.86));
  const stats = await page.evaluate(() => window.probe);
  assert.equal(stats.edges, 276);
  assert.equal(stats.workers, 0);
  assert.equal(stats.maxPending, 1);
  assert.ok(
    Math.abs(stats.aspect - (await stage.evaluate((el) => el.clientWidth / el.clientHeight))) <
      0.001,
  );
  const hubs = stage.locator('.map-landmark').filter({ hasText: /study$/ });
  assert.ok((await hubs.count()) >= (width < 600 ? 3 : 5), 'Name the groups once they settle');

  await tools.click();
  await page.locator('#continuous-graph').click();
  await tools.click();
  await nextPaint(page);
  assert.deepEqual(await map(), original, 'Live motion leaves the original map intact');
  await open();
  await nextPaint(page);
  assert.deepEqual(await state(), settled, 'Reopening restores the settled layout');
  assert.equal(await page.evaluate(() => probe.workers), 0);
  if (width === 1440) await checkOverviewNames({ page, stage, state });
  await checkClusterGuides(session, width);
}

/** @param {LiveSession} session @param {number} width */
async function checkClusterGuides({ page, stage, tools, state }, width) {
  const before = await state();
  const guides = page.locator('#cluster-guides');
  const hubs = stage.locator('.map-landmark[aria-description^="Landmark · Cluster hub"]');
  assert.equal(await page.evaluate(() => probe.guides), 0);
  await tools.click();
  await guides.press('Space');
  await tools.click();
  await hubs.first().waitFor();
  await nextPaint(page);
  assert.ok((await hubs.count()) >= (width < 600 ? 3 : 5));
  assert.deepEqual(await state(), before, 'Guides preserve all positions and the settled camera');
  await stage.focus();
  const controls = await stage.locator('a,button').count();
  for (let i = 0; i < controls; i++) {
    await page.keyboard.press('Tab');
    if (await stage.locator('[aria-description*="Cluster hub"]:focus').count()) break;
  }
  assert.match(await page.locator('#map-preview').innerText(), /Cluster hub linking groups/);
  await stage.press('+');
  await page.waitForFunction(() => knotLibrary.graph.getState().mapOpen.layout?.level === 1);
  await tools.click();
  await page.locator('#continuous-graph').click();
  await hubs.first().waitFor();
  assert.equal(await guides.isChecked(), true);
  assert.equal(
    await page.evaluate(() => probe.guides),
    1,
    'Reuse guides on zoom and layout changes',
  );
  await guides.uncheck();
  await nextPaint(page);
  assert.equal(await stage.locator('[aria-description]').count(), 0);
  assert.equal(await page.evaluate(() => probe.workers), 0);
}

/** @param {Pick<LiveSession,'page'|'stage'|'state'>} session */
async function checkOverviewNames({ page, stage, state }) {
  const settled = await state();
  await stage.getByText('Canopy study', { exact: true }).hover();
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, -160);
  await page.waitForFunction(() => knotLibrary.graph.getState().mapOpen.layout?.level >= 7);
  await page.locator('#whole-map').click();
  // A point that was prominent in the close-up should not keep every
  // other group's name off the overview.
  await page.waitForFunction(() => {
    const layout = knotLibrary.graph.getState().mapOpen?.layout;
    return (
      layout?.level === 0 &&
      layout.slots.filter(({ id }) => knotLibrary.index.byId.get(id).title.endsWith(' study'))
        .length >= 5
    );
  });
  assert.deepEqual((await state()).positions, settled.positions);
}

/** @param {LiveSession} session */
async function checkLargeNetwork({ page, folder, file, open, stage, state }) {
  fixture(folder, 'scale');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(file('scale'));
  const shared = stage.locator('.map-landmark').filter({ hasText: 'Shared label' }).first();
  const id = await shared.getAttribute('data-record');
  const alias = await page.evaluate((id) => knotLibrary.index.byId.get(id).aliases[0], id);
  assert.ok((await shared.locator('small').innerText()).includes(alias));
  assert.ok((await shared.getAttribute('aria-label')).includes(alias));
  await open();
  await page.waitForFunction(() => probe.replies >= 3);
  const initial = await state();
  await stage.hover();
  await page.mouse.wheel(0, -140);
  await page.waitForFunction(() => knotLibrary.graph.getState().mapOpen.camera.radius < 1);
  assert.ok((await state()).camera.radius < initial.camera.radius);
  const moving = await page.evaluate(() => window.probe);
  assert.equal(moving.nodes, 4000);
  assert.equal(moving.edges, 13000);
  if ((await stage.getAttribute('data-renderer')) === 'webgl') {
    assert.ok(moving.frames.length >= 3);
    assert.ok(
      moving.frames.every((n) => n === 4000),
      'Every Live frame draws the entire point set',
    );
  }
  await page.locator('#view-idle').click();
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => probe.workers === 1);
  await page.locator('#view-library').click();
  assert.equal(await page.evaluate(() => window.probe.workers), 0);
}

/** @param {LiveSession} session */
async function checkCanvasFallback({ page, file, open, stage, state, tools }) {
  await blockAcceleration(page);
  await page.goto(file('demo'));
  await open();
  await page.locator('.map-stage[data-physics="local"]').waitFor();
  assert.equal(await stage.getAttribute('data-renderer'), 'canvas');
  const local = await state();
  await nextPaint(page);
  assert.notDeepEqual((await state()).positions, local.positions);
  await tools.click();
  await page.locator('#cluster-guides').check();
  await stage.locator('[aria-description*="Cluster hub"]').first().waitFor();
}

/**
 * @param {import('playwright').BrowserContext} context
 * @param {string} folder
 * @param {ExampleIds} ids
 */
module.exports = async function checkLiveNetwork(context, folder, ids) {
  const page = await context.newPage();
  try {
    const session = liveSession(page, folder, ids);
    await observeSimulation(page);
    await checkWorkerMotion(session);
    const paused = await checkVisibilityAndPause(session);
    const dragged = await dragPausedRecord(session, paused);
    await dragAfterSettling(session, dragged);
    await checkMotionPreference(session);
    for (const width of [1440, 390]) {
      await checkZoomHistory(session, width);
      await checkEvidenceReturn(session);
    }
    await checkFilterRecovery(session);
    fixture(folder, 'clusters');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await checkSettledNames(session);
    for (const width of [1440, 360]) await checkClusterFit(session, width);
    await checkLargeNetwork(session);
    await checkCanvasFallback(session);
    console.log(
      'Live network motion, drawing, drag, zoom, evidence, history, Idle and fallback passed.',
    );
  } finally {
    await page.close();
  }
};
