/* Save a preference through the same owner session used for note editing. */
const assert = require('node:assert/strict');
const { nextPaint } = require('./support.cjs');

/** @param {BrowserPage} page */
async function openPriority(page) {
  await page.locator('.map-stage [aria-current="true"]').waitFor();
  await page.locator('#jump-context').click();
  const panel = page.locator('.map-priority');
  await panel.locator('summary').press('Enter');
  const choice = panel.getByLabel(/^Priority for /);
  await choice.waitFor();
  return {
    choice,
    /** @param {PriorityChoice} level @param {boolean} [conflict] */
    async save(level, conflict = false) {
      await choice.selectOption(level);
      await panel.getByRole('button', { name: 'Save priority' }).press('Enter');
      const message = conflict ? /changed elsewhere/ : /Priority saved/;
      await panel.getByRole('status').filter({ hasText: message }).waitFor();
      assert.equal(await choice.evaluate((el) => el === document.activeElement), true);
    },
  };
}

/** @param {EditorSession} session @param {string} url */
async function checkPriorities({ page, context, history, ids }, url) {
  const before = history(ids.plain);
  const route = url + '#view=graph&id=' + encodeURIComponent(ids.plain);
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(route);
  await page.locator('.map-stage').waitFor();
  const tools = page.locator('#live-tools > summary');
  const guides = page.getByRole('checkbox', { name: 'Cluster guides' });
  await tools.click();
  assert.equal(await guides.isChecked(), false);
  await guides.press('Space');
  await page.locator('#cluster-status').filter({ hasText: /Saved/ }).waitFor();
  assert.equal(await guides.evaluate((el) => el === document.activeElement), true);
  await tools.click();
  const session = await openPriority(page);
  assert.equal(await session.choice.inputValue(), 'default');
  const camera = () => page.evaluate(() => knotLibrary.graph.getState().mapOpen.camera);
  const initial = await camera();
  const second = await context.newPage();
  try {
    await second.goto(route);
    const stale = await openPriority(second);
    await session.save('landmark');
    await nextPaint(page);
    assert.deepEqual(await camera(), initial);
    assert.match(await page.locator('#map-preview').innerText(), /Landmark · Saved map priority/);
    await stale.save('normal', true);
    await second.reload();
    assert.equal(await (await openPriority(second)).choice.inputValue(), 'landmark');
  } finally {
    await second.close();
  }
  const entity = await page.evaluate(
    () =>
      knotLibrary.index.nodes.find((n) => n.role === 'entity' && n.title === 'Garden project').id,
  );
  await page.evaluate((id) => knotLibrary.navigate({ view: 'graph', id }), entity);
  const subject = await openPriority(page);
  await subject.save('important');
  await page.reload();
  const refreshed = await openPriority(page);
  assert.equal(await refreshed.choice.inputValue(), 'important');
  await refreshed.save('default');
  assert.deepEqual(await page.evaluate(() => knotLibrary.index.model.graph_priorities), {
    automatic: true,
    records: { [ids.plain]: 'landmark' },
  });
  assert.deepEqual(history(ids.plain), before);
}

module.exports = { checkPriorities };
