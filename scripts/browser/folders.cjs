/* Exercise the real offline tree using links, focus, buttons and browser history. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { snapshot, nextPaint } = require('./support.cjs');

/** @param {BrowserPage} page */
function explorer(page) {
  const tree = page.getByRole('tree', { name: 'Note folders' });
  /** @param {string | RegExp} name */
  const item = (name) => tree.getByRole('treeitem', { name });
  const current = tree.locator('[aria-current="page"]');
  const focused = () => page.evaluate(() => document.activeElement.getAttribute('data-title'));
  return { tree, item, current, focused };
}

/** @param {LibrarySession} session */
async function checkKeyboard({ page, ids, folder }) {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(snapshot(folder) + '#view=library');
  const { tree, item, current, focused } = explorer(page);
  const project = item(/^Community garden project/);
  assert.equal(await tree.locator('[tabindex="0"]').count(), 1);
  assert.equal(await item(/^Subjects/).getAttribute('aria-expanded'), 'true');
  await current.focus();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowRight');
  assert.equal(await focused(), 'Community garden project');
  await page.keyboard.press('ArrowRight');
  assert.equal(await project.getAttribute('aria-expanded'), 'true');
  await page.keyboard.press('ArrowRight');
  assert.equal(await focused(), 'Community garden plan');
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), null);
  await page.keyboard.press('ArrowLeft');
  assert.equal(await focused(), 'Community garden project');
  await page.keyboard.press('Space');
  assert.equal(await project.getAttribute('aria-expanded'), 'false');
  await page.keyboard.press('Enter');
  const url = page.url();
  assert.equal(await page.evaluate(() => knotLibrary.selection.group), ids.project);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'selection-title');
  const note = page.url();
  await current.focus();
  await page.keyboard.press('End');
  assert.equal(await focused(), 'Projects');
  await page.keyboard.press('Home');
  assert.equal(await focused(), 'All notes');
  await page.keyboard.type('rainw');
  assert.equal(await focused(), 'Rainwater trial');
  await page.keyboard.press('ArrowUp');
  assert.equal(await focused(), 'Garden and conservation');
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  assert.equal(await focused(), 'Community garden project');
  assert.equal(await project.getAttribute('aria-expanded'), 'false');
  await page.getByRole('button', { name: 'Show current' }).click();
  assert.equal(await focused(), 'Community garden plan');
  await item(/^Note kinds/).click();
  assert.equal(await project.getAttribute('aria-expanded'), 'true');
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  assert.equal(page.url(), note, 'Opening a sibling branch leaves the note untouched');
  await page.goBack();
  assert.equal(page.url(), url);
  assert.equal(await item(/^Note kinds/).getAttribute('aria-expanded'), 'false');
  await page.goForward();
  assert.equal(page.url(), note);
  assert.equal(await item(/^Note kinds/).getAttribute('aria-expanded'), 'true');
  await current.focus();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('*');
  assert.equal(await item(/^Garden volunteers/).getAttribute('aria-expanded'), 'true');
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  await page.getByRole('button', { name: 'Collapse all' }).click();
  assert.equal(await tree.locator('[aria-expanded=true]').count(), 0);
  assert.equal(page.url(), note);
  await page.reload();
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  assert.equal(await project.getAttribute('aria-expanded'), 'true');
  assert.equal(await tree.locator('[tabindex="0"]').count(), 1);
}

/** @param {LibrarySession} session */
async function checkCollections({ page, ids }) {
  const { item, current } = explorer(page);
  const query = page.locator('#knowledge-search');
  await query.fill('rainwater');
  await page.locator('#search-results .record-choice').first().waitFor();
  await page.locator('#search-options > summary').click();
  await page.locator('#note-kind').selectOption('Question');
  await page.locator('#search-options > summary').click();
  assert.match(await page.locator('#search-results').innerText(), /No matching records/);
  assert.match(await page.locator('#search-scope').innerText(), /Question/);
  await page.locator('#show-folders').click();
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  await item('Wait for the tank').click();
  assert.equal(await current.getAttribute('data-record'), ids.decision_note);
  assert.equal(await query.inputValue(), 'rainwater');
  assert.equal(await page.locator('#note-kind').inputValue(), 'Question');
  await page.locator('#show-results').click();
  assert.match(await page.locator('#search-results').innerText(), /No matching records/);
  await page.locator('#clear-search').click();
  assert.equal(await query.inputValue(), '');
  assert.equal(await page.locator('#note-kind').inputValue(), '');
  assert.equal(await current.getAttribute('data-record'), ids.decision_note);
  await query.fill('independent question');
  await page.locator('#search-results .record-choice').first().click();
  await page.locator('#show-folders').click();
  assert.equal(await current.getAttribute('data-record'), ids.isolated);
  assert.equal(await page.evaluate(() => knotLibrary.selection.folder), undefined);
}

/** @param {LibrarySession} session */
async function checkNarrowBrowser({ page, folder, ids }) {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('about:blank');
  await page.goto(snapshot(folder) + '#view=library');
  const { item, current, tree } = explorer(page);
  assert.ok(await tree.isVisible());
  await item(/^Community garden project/).click();
  const list = page.getByRole('button', { name: 'View list' });
  const target = await list.boundingBox();
  assert.ok(target.y + target.height <= (await tree.boundingBox()).y);
  await list.click();
  assert.equal(await tree.isVisible(), false);
  assert.equal(await page.locator('#reader-panel .note-entry').count(), 6);
  await page.locator('#index-order').selectOption('modified');
  await page
    .locator('#reader-panel .note-entry')
    .filter({ hasText: 'Community garden plan' })
    .first()
    .click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.garden);
  const main = page.locator('#main-panel');
  await main.evaluate((el) => (el.scrollTop = 275));
  const browse = page.getByRole('button', { name: 'Browse notes' });
  await browse.click();
  assert.ok(await main.evaluate((node) => node.hasAttribute('inert')));
  assert.equal(await current.getAttribute('data-record'), ids.garden);
  await page.keyboard.press('Escape');
  assert.equal(await tree.isVisible(), false);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'toggle-navigation');
  assert.equal(await main.evaluate((el) => el.scrollTop), 275);
  await page.goBack();
  assert.equal(await page.locator('#index-order').inputValue(), 'modified');
  assert.ok(await page.locator('#index-order').isVisible());
  await page.getByRole('button', { name: 'Browse folders' }).click();
  assert.ok(await tree.isVisible());
  await item('Community garden plan').click();
  await browse.click();
  await item('Water conservation').click();
  await page.getByRole('button', { name: 'Back to reading' }).click();
  assert.equal(await main.evaluate((el) => el.hasAttribute('inert')), false);
  assert.equal(await page.evaluate(() => knotLibrary.selection.id), ids.garden);
  assert.ok(await main.evaluate((el) => el.scrollWidth <= el.clientWidth));
  await page.setViewportSize({ width: 701, height: 440 });
  const collapse = page.locator('#collapse-folders');
  await collapse.evaluate((el) => {
    el.textContent = 'Collapse all open folders';
  });
  const control = await collapse.boundingBox();
  const rows = await tree.boundingBox();
  assert.ok(control.y + control.height <= rows.y, 'Wrapped controls stay above the tree');
  await page.locator('#selection-title').evaluate((el) => {
    el.textContent = 'A multi-line title for a short reading window '.repeat(4);
  });
  await main.evaluate((el) => (el.scrollTop = el.scrollHeight));
  const frame = await main.boundingBox();
  const title = await page.locator('#selection-title').boundingBox();
  const explore = await page.locator('#explore-selection').boundingBox();
  assert.ok(title.y + title.height <= frame.y, 'A long title scrolls away with the text');
  assert.ok(explore.y >= frame.y && explore.y + explore.height < frame.y + frame.height / 2);
}

/** @param {LibrarySession} session */
async function checkLargeFolder({ page, folder, ids }) {
  // Only the browser projection is extended. Never write a dataset for a layout test.
  const model = await page.evaluate(() => structuredClone(knotLibrary.index.model));
  const input = model.notes[ids.isolated];
  for (let i = 0; i < 205; i++) {
    const title = 'Field notebook ' + String(i).padStart(3, '0');
    const id = 'urn:example:field:' + i;
    model.notes[id] = { ...input, title, id };
  }
  const template = await fs.readFile(path.join(folder, 'library.html'), 'utf8');
  await fs.writeFile(
    path.join(folder, 'notebooks.html'),
    template.replace(
      /(<script id="library-data" type="application\/json">)[\s\S]*?(<\/script>)/,
      (_, start, end) => start + JSON.stringify(model).replace(/</g, '\\u003c') + end,
    ),
  );
  await page.setViewportSize({ width: 1024, height: 700 });
  const root = snapshot(folder, 'notebooks') + '#view=library&folder=kinds&group=Question';
  await page.goto(root);
  const { tree, item, current, focused } = explorer(page);
  const files = tree.locator('[data-record]');
  assert.ok((await files.count()) <= 100);
  assert.equal(await files.first().getAttribute('aria-setsize'), '206');
  await item(/^Next /).press('Enter');
  assert.equal(await focused(), await files.first().innerText());
  assert.ok(Number(await files.first().getAttribute('aria-posinset')) > 1);
  assert.equal(await page.locator('.note-index .note-entry').count(), 100);
  await page.locator('.note-index').getByRole('button', { name: 'Next' }).click();
  const first = page.locator('.note-index .note-entry').first();
  assert.ok(await first.evaluate((node) => document.activeElement === node));
  assert.equal(await page.locator('#main-panel').evaluate((node) => node.scrollTop), 0);
  const pageTitle = await first.innerText();
  await first.click();
  await page.goBack();
  assert.equal(await first.innerText(), pageTitle);
  const find = page.getByLabel('Find in this folder');
  await find.fill('notebook 204');
  await page.locator('.note-index .note-entry').click();
  assert.equal(await current.getAttribute('aria-posinset'), '206');
  assert.equal(await current.getAttribute('aria-level'), '3');
  await page.goBack();
  assert.equal(await find.inputValue(), 'notebook 204');
  assert.equal(await page.locator('.note-index .note-entry').count(), 1);
  await page.goForward();
  await page.reload();
  await nextPaint(page);
  assert.equal(await current.innerText(), 'Field notebook 204');
  assert.ok(
    await current.evaluate((el) => {
      const frame = el.closest('[role=tree]').getBoundingClientRect();
      const row = el.getBoundingClientRect();
      return row.top >= frame.top && row.bottom <= frame.bottom;
    }),
    'A deep link reveals its row even on the last tree page',
  );
  await page.locator('#folder-path a').last().click();
  await find.fill('notebook 204');
  await page.locator('#view-graph').click();
  await page.locator('#view-library').click();
  assert.equal(page.url(), root);
  assert.equal(await find.inputValue(), 'notebook 204');
}

/** @param {LibrarySession} session */
async function checkTree(session) {
  await checkKeyboard(session);
  await checkCollections(session);
  await checkNarrowBrowser(session);
  await checkLargeFolder(session);
  console.log(
    'Library tree, keyboard navigation, folder links, filters and narrow reading passed.',
  );
}
module.exports = { checkTree };
