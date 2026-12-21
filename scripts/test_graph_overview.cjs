/* Verify the real drawing calls, including on browsers without WebGL. */
const assert = require('node:assert/strict');
const { snapshot } = require('./browser/support.cjs');
const { blockAcceleration } = require('./browser/fallback.cjs');

/** @typedef {{page:BrowserPage, map:import('playwright').Locator, file: string, ids: ExampleIds}} OverviewSession */

/** @param {BrowserPage} page */
async function observeLayout(page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.addInitScript(() => {
    window.marks = window.started = window.prepared = 0;
    const probe = document.createElement('canvas');
    window.supportsGL = !!(
      probe.getContext('webgl2') ||
      probe.getContext('webgl')?.getExtension('OES_element_index_uint')
    );
    window.Worker = class extends Worker {
      /** @param {string|URL} url @param {WorkerOptions} [options] */
      constructor(url, options) {
        super(url, options);
        started++;
        this.addEventListener('message', ({ data }) => {
          prepared++;
          window.layout = data;
        });
      }
      /** @override @param {LayoutInput} data */
      postMessage(data) {
        window.fields = Object.keys(data.nodes[0]).sort();
        if (window.hold) window.release = () => super.postMessage(data);
        else super.postMessage(data);
      }
    };
    for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
      if (!type) continue;
      const draw = type.prototype.drawArrays;
      /** @param {number} mode @param {number} start @param {number} count */
      type.prototype.drawArrays = function (mode, start, count) {
        if (mode === this.POINTS) window.marks = count;
        return draw.call(this, mode, start, count);
      };
      const indexed = type.prototype.drawElements;
      /** @param {number} mode @param {number} count @param {number} format @param {number} offset */
      type.prototype.drawElements = function (mode, count, format, offset) {
        if (mode === this.POINTS) window.marks = count;
        return indexed.call(this, mode, count, format, offset);
      };
    }
    const canvas = CanvasRenderingContext2D.prototype;
    for (const name of /** @type {const} */ (['clearRect', 'arc', 'fillRect'])) {
      Reflect.set(
        canvas,
        name,
        new Proxy(canvas[name], {
          apply(target, context, args) {
            if (context.canvas.classList.contains('map-base')) {
              window.marks = name === 'clearRect' ? 0 : marks + 1;
            }
            return Reflect.apply(target, context, args);
          },
        }),
      );
    }
  });
}

/** @param {OverviewSession} session */
async function cancelPendingLayout({ page, file }) {
  // A pending layout cannot mount the map behind Library or steal focus.
  await page.goto(file + '#view=library');
  assert.equal(await page.evaluate(() => started), 0);
  await page.evaluate(() => {
    window.hold = true;
  });
  await page.locator('#view-graph').click();
  await page.locator('#map-contents[aria-busy=true]').waitFor();
  await page.locator('#view-library').click();
  await page.evaluate(() => release());
  await page.waitForFunction(() => prepared === 1);
  assert.equal(await page.locator('.map-stage').count(), 0);
  assert.equal(await page.evaluate(() => knotLibrary.selection.view), 'library');
  await page.goto('about:blank');
}

/** @param {OverviewSession} session */
async function inspectWhileLoading({ page, file, ids, map }) {
  // The text list remains usable before positions arrive. The latest
  // selection, including any evidence already opened, wins the race.
  await page.goto(file + '#view=library&id=' + encodeURIComponent(ids.project));
  await page.evaluate(() => {
    window.hold = true;
  });
  await page.locator('#explore-selection').click();
  const connection = page
    .locator('#connection-list .connection')
    .filter({ hasText: 'Accepted' })
    .first();
  await connection.getByRole('button', { name: 'Inspect' }).click();
  assert.ok(await page.locator('#active-relationship blockquote').first().isVisible());
  await page.locator('#active-relationship').press('Escape');
  await connection.locator('a').click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.concept);
  await page.evaluate(() => {
    document.documentElement.style.setProperty('--entity', '#4689');
    release();
  });
  assert.equal(await map.locator('[aria-current=true]').getAttribute('data-record'), ids.concept);
  if ((await map.getAttribute('data-renderer')) === 'webgl') {
    const color = await map.locator('.map-base').evaluate((canvas) => {
      if (!(canvas instanceof HTMLCanvasElement)) throw new Error('Missing base canvas');
      const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
      const program = gl.getParameter(gl.CURRENT_PROGRAM);
      return [...gl.getUniform(program, gl.getUniformLocation(program, 'entity'))].map((c) =>
        Math.round(c * 255),
      );
    });
    assert.deepEqual(color, [68, 102, 136, 153]);
  }
}

/** @param {OverviewSession} session */
async function checkFilteredMarks({ page, file, map }) {
  await page.goto('about:blank');
  await page.goto(file);
  const count = () => page.evaluate(() => marks);
  await map.waitFor({ timeout: 5000 });
  assert.equal(await page.evaluate(() => prepared), 1, 'The worker computed the layout');
  assert.deepEqual(await page.evaluate(() => fields), ['id', 'role', 'title']);
  const renderer = await map.getAttribute('data-renderer');
  assert.equal(renderer, (await page.evaluate(() => window.supportsGL)) ? 'webgl' : 'canvas');
  assert.equal(await count(), 14, 'Every record has a mark');
  assert.equal(await page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera.radius), 1);
  assert.ok((await map.locator('.map-landmark').count()) < 14);
  assert.match(await page.locator('.map-grouped').innerText(), /14 records/);
  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  assert.equal(await count(), 2);
  await page.locator('#claim-origin').selectOption('Inferred');
  assert.match(
    await page.locator('#map-contents').innerText(),
    /No records match the current filters/,
  );
  assert.equal(await map.count(), 0);
  await page.locator('#clear-filters').click();
  assert.equal(await page.evaluate(() => prepared), 1);
  assert.equal(await count(), 14);
  await page.locator('.graph-filters > summary').click();
  return renderer;
}

/** @param {OverviewSession} session */
async function selectUnlabelledMark({ page, map }) {
  const count = () => page.evaluate(() => marks);
  // Point at a real mark with no visible name. A hover can reveal the
  // name, a click can follow the record, and neither needs a cluster button.
  const point = await map.evaluate((el) => {
    const { left, top, width, height } = el.getBoundingClientRect();
    const frame = LibraryMapLayout.view(
      width,
      height,
      knotLibrary.graph.getState().mapOpen.camera,
      layout,
      // Only the projection is needed, no picking or mark traversal.
      new Map(),
    );
    const named = new Set(
      [...el.querySelectorAll('.map-landmark')].map((l) => l.getAttribute('data-record')),
    );
    for (const [id, p] of layout.positions) {
      if (named.has(id)) continue;
      const q = frame.project(p);
      const x = left + q.x,
        y = top + q.y;
      if (document.elementFromPoint(x, y) === el) return { x, y, id };
    }
    return null;
  });
  assert.ok(point);
  await page.mouse.move(point.x, point.y);
  await map.locator('[data-record="' + point.id + '"]').waitFor({ timeout: 2000 });
  await page.mouse.click(point.x, point.y);
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), point.id);
  await page.goBack();
  assert.equal(await count(), 14);
}

/** @param {OverviewSession} session */
async function checkHiddenMark({ page, file, ids, map }) {
  await page.goto(file + '#view=graph&id=' + encodeURIComponent(ids.trial));
  const distance = page.locator('.map-focus select');
  await distance.selectOption('1');
  assert.equal(
    await page.evaluate(() => marks),
    9,
    'Only draw the selected record and its eight neighbours',
  );
  await distance.selectOption('0');
  assert.equal(await page.evaluate(() => marks), 1);
  // Click where a hidden point would be in this exact camera. It must act
  // like empty space and step out of isolation without following the point.
  const position = await map.evaluate((el, id) => {
    const camera = knotLibrary.graph.getState().mapOpen.camera;
    const frame = LibraryMapLayout.view(el.clientWidth, el.clientHeight, camera, layout, new Map());
    return frame.project(layout.positions.get(id));
  }, ids.concept);
  await map.click({ position });
  assert.equal(await distance.inputValue(), '');
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.trial);
}

/** @param {OverviewSession} session @param {string} renderer */
async function checkRendererRecovery({ page, file, ids, map }, renderer) {
  await page.goto(file + '#view=graph&id=' + encodeURIComponent(ids.isolated));
  const selected = map.locator('[aria-current=true]');
  assert.equal(await selected.getAttribute('data-record'), ids.isolated);
  if (renderer === 'webgl') {
    const lost = await map.locator('.map-base').evaluate((canvas) => {
      if (!(canvas instanceof HTMLCanvasElement)) throw new Error('Missing base canvas');
      const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
      const ext = gl.getExtension('WEBGL_lose_context');
      ext?.loseContext();
      return !!ext;
    });
    if (lost) {
      await page.locator('.map-stage[data-renderer=canvas]').waitFor({ timeout: 3000 });
      assert.equal(await selected.getAttribute('data-record'), ids.isolated);
      await map.press('+');
      await page.waitForFunction(() => document.querySelector('.map-count').textContent === '115%');
    }
  }
  await blockAcceleration(page);
  await page.reload();
  assert.equal(await map.getAttribute('data-renderer'), 'canvas');
  assert.equal(await selected.getAttribute('data-record'), ids.isolated);
  assert.equal(await page.evaluate(() => prepared), 0);
  await selected.press('Enter');
  assert.equal(await page.evaluate(() => marks), 1, 'Canvas also omits the background');
  assert.match(await page.locator('#graph-status').innerText(), /No saved connections/);
}

/**
 * @param {import('playwright').BrowserContext} context
 * @param {string} folder
 * @param {ExampleIds} ids
 */
module.exports = async function checkOverview(context, folder, ids) {
  const page = await context.newPage();
  try {
    const session = { page, map: page.locator('.map-stage'), file: snapshot(folder), ids };
    await observeLayout(page);
    await cancelPendingLayout(session);
    await inspectWhileLoading(session);
    const renderer = await checkFilteredMarks(session);
    await selectUnlabelledMark(session);
    await checkHiddenMark(session);
    await checkRendererRecovery(session, renderer);
    console.log(
      'Offline overview, worker, ' +
        renderer +
        ' drawing, filtering, mark selection and fallback passed.',
    );
  } finally {
    await page.close();
  }
};
