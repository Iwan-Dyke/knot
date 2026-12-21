/* Theme paths in exported files, with and without dataset-owned overrides. */
const assert = require('node:assert/strict');
const { fixture } = require('./fixtures.cjs');
const { snapshot } = require('./support.cjs');

const projects = '#view=library&folder=theme%3Aprojects';

/** @param {BrowserPage} page */
function directory(page) {
  const tree = page.getByRole('tree', { name: 'Note folders' });
  const current = tree.locator('[aria-current="page"]');
  /** @param {string} name */
  const item = (name) => tree.locator('[data-title="' + name + '"]');
  const crumbs = () => page.locator('#folder-path a').allTextContents();
  const titles = () => page.locator('.note-index .entry-content strong').allTextContents();
  return { tree, current, item, crumbs, titles };
}

/** @param {LibrarySession} session */
async function checkSharedNotes({ page, folder, ids }) {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(snapshot(folder) + '#view=library');
  const { current, item, crumbs, titles } = directory(page);
  await page.locator('#collapse-folders').click();
  await page.locator('#search-options > summary').click();
  await page.locator('[data-branch="themes"] > summary').click();
  const learning = page.locator('[data-branch="theme:learning"]');
  await learning.locator(':scope > summary').click();
  await learning.getByRole('button', { name: 'Notes', exact: true }).click();
  await page.locator('#search-options > summary').click();
  const results = page.locator('#search-results .record-title');
  const matches = await results.allTextContents();
  assert.equal(matches.length, 4);
  assert.equal(await page.locator('#search-scope').innerText(), 'Learning · Notes');
  await page.locator('#show-folders').click();
  assert.equal(await current.getAttribute('data-title'), 'Learning');
  assert.deepEqual((await titles()).sort(), [...matches].sort());
  assert.equal((await titles())[0], 'Water conservation');
  const headings = page.locator('.theme-section');
  assert.match(await headings.first().innerText(), /Only in Learning\s*1/);
  assert.match(await headings.last().innerText(), /Also in Projects\s*3/);
  await headings.getByRole('link', { name: 'Projects' }).click();
  assert.equal((await titles())[0], 'Wait for the tank');
  await item('Learning').click();
  assert.equal(await current.getAttribute('data-title'), 'Learning');
  await page.locator('#show-results').click();
  assert.deepEqual(await results.allTextContents(), matches);
  await results.filter({ hasText: 'Rainwater trial' }).click();
  await page.locator('#show-folders').click();
  assert.deepEqual(await crumbs(), ['All notes', 'Learning']);
  assert.equal(await current.getAttribute('data-record'), ids.trial_note);
}

/** @param {LibrarySession} session */
async function checkAutomatic({ page, folder, ids }) {
  const { item, current, titles } = directory(page);
  await page.goto(snapshot(folder, 'automatic') + '#view=library');
  assert.equal(await item('Subjects').getAttribute('aria-expanded'), 'false');
  await item('Projects').click();
  const folders = ['Garden volunteers', 'Rainwater tank', 'Water conservation'];
  const entries = [...folders, 'Community garden plan', 'Open day'];
  assert.deepEqual(await titles(), entries);
  assert.equal(await page.locator('#index-count').innerText(), '11 notes');
  assert.equal(await page.locator('.theme-section').count(), 0);
  assert.equal(await page.locator('.shared-themes').innerText(), 'Also in Learning');
  await page.locator('#index-order').selectOption('modified');
  assert.deepEqual((await titles()).slice(0, 3), folders);
  for (const name of folders) await item(name).press('ArrowRight');
  const members = page.locator('#folder-tree [data-record]');
  const notes = await members.evaluateAll((rows) => rows.map((row) => row.dataset.record));
  assert.equal(notes.length, 11);
  assert.equal(new Set(notes).size, 11);
  assert.ok(!notes.includes(ids.reading), 'A subject alone cannot add a note to Projects');
  await item('Tank location').press('Enter');
  const deep = page.url();
  await page.reload();
  assert.equal(await current.getAttribute('data-title'), 'Tank location');
  assert.equal(await page.evaluate(() => knotLibrary.selection.group), 'subject:' + ids.tank);
  await page.locator('#folder-path a').last().click();
  assert.equal((await titles()).length, 5);
  await page.goBack();
  assert.equal(page.url(), deep);
  await page.goForward();
  assert.equal(await current.getAttribute('data-title'), 'Rainwater tank');
  await page.goto(snapshot(folder, 'automatic') + projects + '&group=Hypothesis');
  assert.deepEqual(await titles(), ['Rainwater trial'], 'A previous kind bookmark still works');
  assert.equal(await current.getAttribute('data-title'), 'Projects');
  assert.ok(await page.locator('#locate-note').isHidden());
  await page.locator('.note-index .note-entry').click();
  assert.equal(await current.getAttribute('data-record'), ids.trial_note);
}

/** @param {LibrarySession} session */
async function checkOverrides({ page, folder, ids }) {
  const { tree, current, item, crumbs, titles } = directory(page);
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto(snapshot(folder, 'custom') + projects);
  assert.equal(await item('Rainwater tank').count(), 0);
  assert.ok(await item('Water conservation').isVisible());
  assert.equal(await item('Community garden plan').getAttribute('aria-level'), '2');
  await item('This season').press('Enter');
  assert.equal(await page.locator('#index-count').textContent(), '5 notes');
  await item('Site checks').click();
  await page.getByRole('button', { name: 'View list' }).click();
  assert.deepEqual(await titles(), ['Trial readiness check']);
  await page.locator('.note-index .note-entry').click();
  const path = ['All notes', 'Projects', 'This season', 'Site checks'];
  assert.deepEqual(await crumbs(), path);
  const deep = page.url();
  await page.reload();
  assert.deepEqual(await crumbs(), path);
  const main = page.locator('#main-panel');
  await main.evaluate((node) => (node.scrollTop = 120));
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'library');
  assert.equal(page.url(), deep);
  assert.equal(await main.evaluate((node) => node.scrollTop), 120);
  await page.getByRole('button', { name: 'Browse notes' }).click();
  assert.equal(await current.getAttribute('aria-level'), '4');
  assert.equal(await current.getAttribute('data-record'), ids.observation);
  assert.ok(await tree.evaluate((el) => el.scrollWidth <= el.clientWidth));
  await item('Learning').click();
  assert.equal(page.url(), deep);
  await page.keyboard.press('Escape');
  assert.deepEqual(await crumbs(), path);
}

/** @param {LibrarySession} session */
async function checkThemeFolders(session) {
  await checkSharedNotes(session);
  /** @type {ExampleIds} */
  const ids = JSON.parse(fixture(session.folder, 'folders'));
  await checkAutomatic({ ...session, ids });
  await checkOverrides({ ...session, ids });
  console.log('Shared, automatic and owner-arranged theme folders passed.');
}

module.exports = { checkThemeFolders };
