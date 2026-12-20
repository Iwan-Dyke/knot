/* Exercise the moving layout independently of Branch layout and Idle. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');

module.exports = async function checkLiveNetwork(context, folder, ids) {
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('dialog', (dialog) => dialog.accept());
  page.setDefaultTimeout(8000);
  const file = (name) => pathToFileURL(path.join(folder, name + '.html')).href;
  const stage = page.locator('.map-stage');
  const tools = page.locator('#live-tools > summary');
  const toggle = page.locator('#layout-toggle');
  const state = () =>
    page.evaluate(() => {
      const { camera, live } = knotLibrary.graph.getState().mapOpen;
      return { camera, positions: Array.from(live.positions) };
    });
  const paint = () =>
    page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    );
  async function open() {
    await stage.waitFor();
    await tools.click();
    await page.locator('#full-graph').click();
    await tools.click();
    await stage.locator('.map-landmark').first().waitFor();
    assert.equal(await page.locator('#continuous-graph').getAttribute('aria-pressed'), 'false');
    assert.ok(await toggle.isVisible());
  }
  try {
    // Count actual worker replies, numeric inputs, draw calls and terminations.
    await page.addInitScript(() => {
      window.probe = { workers: 0, replies: 0, frames: [], pending: 0, maxPending: 0 };
      window.Worker = class extends Worker {
        constructor(...args) {
          super(...args);
          this.addEventListener('message', ({ data }) => {
            if (!this.live) return;
            probe.replies++;
            probe.pending--;
            probe.output = data.output.length;
          });
        }
        postMessage(data, ...rest) {
          if (data.links) {
            this.live = true;
            probe.workers++;
            probe.fields = Object.keys(data).sort();
            probe.nodes = data.positions.length / 2;
            probe.edges = data.links.length / 2;
          } else if (this.live) {
            probe.maxPending = Math.max(probe.maxPending, ++probe.pending);
          }
          super.postMessage(data, ...rest);
        }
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
        type.prototype.drawArrays = function (mode, start, count) {
          if (mode === this.POINTS && window.knotLibrary?.graph.full) probe.frames.push(count);
          return draw.call(this, mode, start, count);
        };
      }
    });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(file('demo'));
    await open();
    await page.waitForFunction(() => probe.replies >= 4);
    await stage.press('+');
    const first = await state();
    const moreFrames = async () => {
      const n = await page.evaluate(() => probe.replies);
      await page.waitForFunction((n) => probe.replies >= n + 5, n);
    };
    await moreFrames();
    const moved = await state();
    assert.notDeepEqual(moved.positions, first.positions);
    for (const [i, axis] of ['x', 'y'].entries()) {
      assert.ok(
        Math.abs(
          moved.positions[i] - moved.camera[axis] - (first.positions[i] - first.camera[axis]),
        ) < 1e-6,
        'Zoom tracks the moving selection',
      );
    }
    const probe = await page.evaluate(() => window.probe);
    assert.deepEqual(probe.fields, ['links', 'positions']);
    assert.equal(probe.nodes, 14);
    assert.equal(probe.edges, 34);
    assert.equal(probe.output, 28);
    assert.equal(probe.maxPending, 1);
    assert.equal(await page.evaluate(() => knotLibrary.graph.network), null);
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, value: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    const hidden = await state();
    await paint();
    assert.equal(await page.evaluate(() => window.probe.workers), 0);
    assert.deepEqual(await state(), hidden);
    await page.evaluate(() => {
      delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForFunction(() => probe.workers === 1);
    await toggle.click();
    const paused = await state();
    await paint();
    assert.deepEqual(await state(), paused);
    assert.equal(await page.evaluate(() => window.probe.workers), 0);

    // Dragging a name moves just its point when paused, without panning
    // the map, following the link or changing the browser history.
    const current = stage.locator('[aria-current="true"]');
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
    await paint();
    const dragged = await state();
    assert.deepEqual(dragged.camera, grabbed.camera);
    assert.equal(dragged.positions.filter((v, i) => v !== paused.positions[i]).length, 2);
    assert.equal(await page.evaluate(() => window.history.length), history);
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
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.locator('.map-stage[data-physics="paused"]').waitFor();
    await tools.click();
    await page.locator('#continuous-graph').click();
    assert.equal(await stage.getAttribute('data-physics'), null);
    assert.equal(await page.evaluate(() => window.probe.workers), 0);
    await tools.click();

    for (const width of [1440, 390]) {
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
      await paint();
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
      await paint();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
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
      assert.equal(await page.evaluate(() => document.activeElement.dataset.edge), edge);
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

    await page.goto(file('library'));
    await open();
    await stage.press('+');
    const all = await state();
    await page.locator('.graph-filters > summary').click();
    await page.locator('#claim-status').selectOption('Accepted');
    await page.locator('#claim-origin').selectOption('Inferred');
    assert.equal(await stage.count(), 0);
    assert.match(await page.locator('#map-contents').innerText(), /No records match/);
    await page.locator('#clear-filters').click();
    assert.deepEqual(await state(), all);
    const root = path.resolve(__dirname, '..');
    execFileSync(
      path.join(root, '.venv/bin/python'),
      ['tests/library_scale_fixture.py', 'M', path.join(folder, 'scale.html')],
      {
        cwd: root,
        env: { ...process.env, PYTHONPATH: path.join(root, 'src') },
      },
    );
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(file('scale'));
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

    await page.addInitScript(() => {
      window.Worker = class {
        constructor() {
          throw Error('Worker blocked');
        }
      };
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type, ...args) {
        return type.startsWith('webgl') ? null : get.call(this, type, ...args);
      };
    });
    await page.goto(file('demo'));
    await open();
    await page.locator('.map-stage[data-physics="local"]').waitFor();
    assert.equal(await stage.getAttribute('data-renderer'), 'canvas');
    const local = await state();
    await paint();
    assert.notDeepEqual((await state()).positions, local.positions);
    assert.deepEqual(errors, []);
    console.log(
      'Live network motion, drawing, drag, zoom, evidence, history, Idle and fallback passed.',
    );
  } finally {
    await page.close();
  }
};
