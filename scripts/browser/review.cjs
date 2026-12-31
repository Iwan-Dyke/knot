/* Follow an actual graph edge into review, inspect its exact source, and return offline. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { fixture } = require('./fixtures.cjs');
const { nextPaint, snapshot } = require('./support.cjs');

/** @param {BrowserPage} page */
async function current(page) {
  return page.locator('.review-row[aria-current="true"]').getAttribute('data-target');
}

/** @param {BrowserPage} page */
async function fits(page) {
  const overflow = await page.evaluate(() =>
    [
      document.body,
      ...document.querySelectorAll(
        '.app-header, .app-header nav, #review-panel, #review-nav, #main-panel, dialog[open]',
      ),
    ]
      .filter((el) => el.clientWidth && el.scrollWidth > el.clientWidth + 1)
      .map((el) => el.id || el.tagName),
  );
  assert.deepEqual(overflow, [], 'Review fits without horizontal scrolling');
}

/** @param {BrowserPage} page @param {string} folder */
async function largeQueue(page, folder) {
  fixture(folder, 'scale');
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(snapshot(folder, 'scale') + '#view=review');
  assert.equal(await page.locator('#review-claims span').innerText(), '3334');
  assert.equal(await page.locator('.review-row').count(), 40);
  await page.locator('#review-identities').click();
  const entities = page.locator('.review-groups');
  const search = entities.getByRole('searchbox');
  await search.fill('Historic 0');
  const group = entities.locator('details');
  await group.locator('summary').click();
  const links = group.getByRole('link');
  const first = await links.first().getAttribute('href');
  await group.getByRole('button', { name: 'Next' }).click();
  const next = await links.first().getAttribute('href');
  assert.notEqual(first, next);
  await links.first().click();
  assert.ok(page.url().endsWith(next));
  await page.goBack();
  await search.waitFor();
  assert.equal(await search.inputValue(), 'Historic 0');
  assert.equal(await links.first().getAttribute('href'), next);
  await search.fill('');
  await entities.getByRole('button', { name: 'Next' }).click();
  const name = await group.first().locator('summary').innerText();
  await group.first().locator('summary').click();
  await links.first().click();
  await page.goBack();
  await search.waitFor();
  assert.equal(await group.first().locator('summary').innerText(), name);
  await links.first().waitFor();
}

/** @param {LibrarySession} session */
async function checkReview({ page, folder }) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.setViewportSize({ width: 1400, height: 900 });
  const file = snapshot(folder);
  await page.goto(file + '#view=review');
  await page.locator('.review-row').first().waitFor();
  assert.equal(await page.locator('#review-claims span').innerText(), '8');
  assert.equal(await page.locator('#review-identities span').innerText(), '0');
  assert.equal(await page.locator('#review-actions button').count(), 0);
  assert.match(await page.locator('#review-actions').innerText(), /offline copy.*knot serve/);
  assert.equal(await page.evaluate(() => typeof LibraryReviewEditor), 'undefined');
  await page.screenshot({ path: path.join(folder, 'review.png') });
  await page.locator('#review-identities').click();
  assert.match(await page.locator('#review-title').innerText(), /No pending entity matches/);
  const group = page.locator('.review-groups details').filter({ hasText: 'Rainwater tank' });
  await group.locator('summary').press('Enter');
  await group.getByRole('link').first().click();
  assert.match(await page.locator('#review-title').innerText(), /Rainwater tank/);
  assert.equal(await page.locator('#review-claims').getAttribute('aria-pressed'), 'true');
  await page.goBack();
  await group.locator('a').first().waitFor();
  await page.locator('#review-history').click();
  assert.match(await page.locator('#review-details').innerText(), /Corrected by/);
  await page.locator('#review-claims').click();
  const search = page.locator('#review-search');
  await search.fill('unknown term');
  assert.equal(await page.locator('.review-row').count(), 0);
  assert.match(await page.locator('#review-list').innerText(), /No matches/);
  await search.fill('garden water conservation');
  await page.locator('.review-row').press('Enter');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'review-title');
  const selected = await current(page);
  const url = page.url();
  assert.equal(new URLSearchParams(new URL(url).hash.slice(1)).get('target'), selected);
  assert.ok(!url.includes('conservation'));
  const evidence = page.locator('#review-details');
  const quote = await evidence.locator('blockquote').first().textContent();
  assert.match(await evidence.innerText(), /Earlier revision/);
  await page.setViewportSize({ width: 1130, height: 475 });
  await evidence.getByText('Claim and source details', { exact: true }).click();
  const open = evidence.getByRole('button', { name: 'Open pinned source' });
  await open.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  const scroll = () => page.locator('#main-panel').evaluate((el) => el.scrollTop);
  const before = await scroll();
  assert.ok(before > 0);
  await open.press('Enter');
  assert.equal(await page.locator('#reader-panel mark').textContent(), quote);
  assert.equal(await page.locator('#back-selection').innerText(), '← Review');
  await page.locator('#back-selection').click();
  await page.waitForURL(url);
  await nextPaint(page);
  assert.equal(await current(page), selected);
  assert.equal(await search.inputValue(), 'garden water conservation');
  assert.equal(await evidence.locator('details[open]').count(), 1);
  assert.equal(await scroll(), before);
  await page.goForward();
  await page.locator('#reader-panel mark').waitFor();
  await page.goBack();
  await page.waitForURL(url);
  await page.locator('#view-idle').press('Enter');
  await page.locator('#idle-exit').click();
  await page.waitForURL(url);
  await nextPaint(page);
  assert.equal(await current(page), selected);
  assert.equal(await search.inputValue(), 'garden water conservation');
  assert.equal(await scroll(), before);
  await page.reload();
  assert.equal(await current(page), selected);
  assert.equal(await search.inputValue(), '', 'The query is local to the session');

  // Open the list between the resize and the media query's change event.
  // The later notification must not undo a user's choice or hide focused input.
  await page.evaluate(() => {
    window.addEventListener('resize', () => document.getElementById('review-browse').click(), {
      once: true,
    });
  });
  const browse = page.locator('#review-browse');
  await page.setViewportSize({ width: 820, height: 844 });
  await nextPaint(page);
  assert.equal(await browse.getAttribute('aria-expanded'), 'true');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'review-search');
  await page.setViewportSize({ width: 1130, height: 844 });
  await nextPaint(page);
  assert.equal(await browse.getAttribute('aria-expanded'), 'false');

  for (const width of [820, 700, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await fits(page);
    await browse.press('Enter');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'review-search');
    await fits(page);
    await page.keyboard.press('Escape');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'review-browse');
    if (width === 390) await page.screenshot({ path: path.join(folder, 'review-narrow.png') });
  }
  await browse.click();
  await page.locator('.review-row').first().click();
  await page.getByRole('button', { name: 'Next review item' }).click();
  await fits(page);
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(snapshot(folder, 'demo'));
  await page.locator('.map-verb').first().waitFor();
  const edge = await page
    .locator('.map-verb')
    .evaluateAll((buttons) =>
      buttons
        .map((el) => el.getAttribute('data-edge'))
        .find((id) => knotLibrary.index.model.claims[id]?.status === 'Unreviewed'),
    );
  assert.ok(edge);
  await page.locator('.map-verb[data-edge="' + edge + '"]').press('Enter');
  await page.locator('#view-review').click();
  assert.equal(await current(page), edge);
  await page.locator('#view-questions').click();
  const row = page.locator('.question-row').filter({ hasText: 'Unreviewed' }).last();
  const target = await row.getAttribute('data-claim');
  if ((await row.getAttribute('aria-expanded')) !== 'true') await row.press('Enter');
  await page.locator('#view-review').click();
  assert.equal(await current(page), target);
  await page.goto(file + '#view=review&queue=claims&target=missing');
  await page.locator('#review-title').getByText('Review item unavailable').waitFor();
  assert.equal(await page.locator('#review-actions button').count(), 0);
  await largeQueue(page, folder);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
}
module.exports = { checkReview, fits, current };
