/* Exercise the default exploration path with real labels, history and keyboard
   focus. No dependency on a particular canvas engine or generated note ID. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

module.exports = async function checkContinuousGraph(page, folder, ids) {
  const url = pathToFileURL(path.join(folder, 'demo.html')).href;
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  const inspector = page.locator('#active-relationship');
  const preview = page.locator('#map-preview');
  const stage = page.locator('.map-stage');
  const record = (id) => stage.locator('[data-record="' + id + '"]');
  const names = () =>
    stage.locator('.map-landmark').evaluateAll((els) => els.map((el) => el.dataset.record));
  const painted = () =>
    page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    );
  async function checkBounds() {
    const issues = await stage.evaluate((container) => {
      const labels = [...container.querySelectorAll('a,button')];
      const frame = container.getBoundingClientRect(),
        errors = [];
      for (const [i, el] of labels.entries()) {
        const a = el.getBoundingClientRect();
        if (
          a.left < frame.left ||
          a.top < frame.top ||
          a.right > frame.right ||
          a.bottom > frame.bottom
        )
          errors.push('Clipped ' + el.textContent);
        for (const other of labels.slice(i + 1)) {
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
  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 844 });
    await page.goto(url);
    await painted();
    assert.equal(await record(ids.project).getAttribute('aria-current'), 'true');
    assert.ok((await stage.locator('.map-landmark').count()) < 14);
    await checkBounds();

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
      assert.equal(await page.evaluate(() => document.activeElement.dataset.edge), edge.id);
    }
    assert.equal(quotes.size, 1);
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
    await painted();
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
      await painted();
      const box = await record(ids.trial).boundingBox();
      assert.ok(
        box && Math.hypot(box.x - before.x, box.y - before.y) < 3,
        'Repeated zoom keeps the same name under the pointer',
      );
      await checkBounds();
    }
    const settled = await camera();
    assert.ok(Math.abs(zoomed.radius - settled.radius) < 1e-6);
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
    if (width === 390 && page.context().browser().browserType().name() === 'chromium') {
      // Send two real touch contacts through Chromium, including over a label.
      const session = await page.context().newCDPSession(page);
      await session.send('Emulation.setTouchEmulationEnabled', {
        enabled: true,
        maxTouchPoints: 2,
      });
      const box = await stage.boundingBox(),
        x = box.x + box.width / 2,
        y = box.y + box.height / 2;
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
      await painted();
      assert.ok((await camera()).radius < 0.7);
      assert.equal(await page.evaluate(() => knotLibrary.selection.map), 'all');
      await session.send('Emulation.setTouchEmulationEnabled', { enabled: false });
      await session.detach();
    }
    await page.goto(url + '#view=graph&id=' + encodeURIComponent(ids.trial_note));
    assert.equal(await record(ids.trial_note).getAttribute('aria-current'), 'true');
    assert.ok((await preview.innerText()).includes('Rainwater trial'));
    // Firefox may open a duplicate fragment without a state or hashchange.
    await stage.press('+');
    await painted();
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
    // A line disappearing behind this note's name looks like a connection
    // to it. Nothing on the drawing surface should cross its label.
    await page.goto(url + '#view=graph&id=' + encodeURIComponent(ids.isolated));
    await painted();
    assert.match(await page.locator('#graph-status').innerText(), /No saved connections/);
    const crossed = await record(ids.isolated).evaluate((label) => {
      const canvas = label.parentElement.querySelector('canvas.map-detail');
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
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  console.log(
    'Continuous graph, separate claims, pointer zoom, trail, deep links and Idle return passed.',
  );
};
