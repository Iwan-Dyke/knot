/* Review only an ephemeral public dataset, through the real owner HTTP boundary. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { fixture, withServer } = require('./fixtures.cjs');
const { current, fits } = require('./review.cjs');
const { artifacts, withBrowser } = require('./support.cjs');

/** @param {BrowserPage} page @param {string} action */
async function start(page, action) {
  await page
    .locator('#review-actions')
    .getByRole('button', { name: action, exact: true })
    .press('Enter');
  await page.locator('#review-dialog[open]').waitFor();
}

/** @param {BrowserPage} page @param {string} reason */
async function confirm(page, reason) {
  const dialog = page.locator('#review-dialog');
  await dialog.getByLabel('Reason for this decision').fill(reason);
  await dialog.locator('button[type=submit]').click();
}

/** @param {BrowserPage} page @param {string} key @param {string} id */
async function choose(page, key, id) {
  await page.locator('#review-dialog [data-field="' + key + '"]').click();
  const picker = page.locator('#question-picker');
  await picker.getByRole('searchbox').fill(id);
  await picker.locator('.term-choices button').press('Enter');
  assert.equal(
    await page.locator('#review-dialog [data-field="' + key + '"]').getAttribute('title'),
    id,
  );
}

/** @param {BrowserPage} page @param {string} name */
async function entity(page, name) {
  return page.evaluate(
    (label) =>
      Object.values(knotLibrary.index.model.entities).find((item) => item.title === label).id,
    name,
  );
}

/** @param {BrowserPage} page @param {RegExp} message */
async function saved(page, message) {
  await page.locator('#review-dialog').waitFor({ state: 'hidden' });
  assert.match(await page.locator('#review-notice').innerText(), message);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'review-title');
}

/** @param {BrowserPage} page @param {string} folder */
async function correctRelationship(page, folder) {
  const claim = page.locator('.review-row').filter({ hasText: 'Trial timing decision' }).first();
  await claim.click();
  const original = await current(page);
  const quote = await page.locator('#review-details blockquote').first().textContent();
  const dialog = page.locator('#review-dialog');
  await start(page, 'Approve');
  assert.equal(await dialog.getByLabel('Reviewer').inputValue(), '');
  await dialog.locator('button[type=submit]').click();
  assert.equal(await dialog.isVisible(), true, 'A reviewer and reason are required');
  await page.keyboard.press('Escape');
  assert.equal(await current(page), original);
  await start(page, 'Correct');
  await dialog.getByLabel('Reviewer').fill('Test reviewer');
  await confirm(page, 'Correction needs a change.');
  assert.match(await dialog.getByRole('status').innerText(), /Change a record/);
  const subject = await entity(page, 'Garden volunteers');
  const object = await entity(page, 'Rainwater tank');
  await choose(page, 'subject', subject);
  await choose(page, 'object', object);
  await dialog
    .getByRole('combobox', { name: 'Relationship' })
    .selectOption('urn:knot:vocab:relatedTo');
  await dialog.getByLabel('Claim rationale').fill('Record the association only.');
  await fits(page);
  await page.screenshot({ path: path.join(folder, 'correction.png') });
  await confirm(page, 'Preserve the original source.');
  await saved(page, /Correction saved/);
  const replacement = await current(page);
  assert.notEqual(replacement, original);
  const state = await page.evaluate(
    ([oldId, newId]) => {
      const model = knotLibrary.index.model;
      return {
        old: model.historical_claims[oldId].lifecycle,
        active: !!model.claims[oldId],
        claim: model.claims[newId],
      };
    },
    [original, replacement],
  );
  assert.match(state.old, /Superseded$/);
  assert.equal(state.active, false);
  assert.equal(state.claim.status, 'Unreviewed');
  assert.equal(state.claim.origin, 'Inferred');
  assert.equal(state.claim.subject.id, subject);
  assert.equal(state.claim.object.id, object);
  assert.equal(state.claim.predicate, 'urn:knot:vocab:relatedTo');
  assert.equal(state.claim.rationale, 'Record the association only.');
  assert.equal(
    state.claim.classification.status,
    'Unreviewed',
    'The existing organisation is refreshed for the replacement',
  );
  assert.equal(state.claim.evidence[0].quote, quote);
  await page.locator('#review-notice a').click();
  assert.match(await page.locator('#review-details').innerText(), /Preserve the original source/);
  await page.getByRole('link', { name: 'Review corrected relationship' }).click();
  await start(page, 'Approve');
  assert.equal(await dialog.getByLabel('Reviewer').inputValue(), 'Test reviewer');
  await confirm(page, 'Checked the revised wording.');
  await saved(page, /Approved/);
  await page.reload();
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].status, replacement),
    'Accepted',
  );
  assert.ok(!page.url().includes('reviewer'));
}

/** @param {BrowserPage} page @param {string} folder */
async function identityDecisions(page, folder) {
  await page.locator('#review-identities').click();
  assert.equal(await page.locator('.review-row').count(), 2);
  await page.locator('.review-row').filter({ hasText: 'Rainwater experiment' }).click();
  await page.screenshot({ path: path.join(folder, 'match.png') });
  const details = page.locator('#review-details');
  const identifiers = details.getByText('Record identifiers', { exact: true });
  await identifiers.click();
  assert.match(await details.innerText(), /Proposed entity: urn:knot:entity/);
  await details.getByRole('link', { name: 'Community garden plan' }).click();
  await page.locator('#back-selection').click();
  await identifiers.waitFor();
  assert.match(await details.innerText(), /Proposed entity: urn:knot:entity/);
  const trial = await entity(page, 'Rainwater trial');
  const claim = await page.evaluate(() =>
    Object.values(knotLibrary.index.model.claims).find(
      (row) => row.subject.label === 'Garden group',
    ),
  );
  const original = await current(page);
  await start(page, 'Correct');
  await choose(page, 'entity', trial);
  await page.locator('#review-dialog').getByLabel('Reviewer').fill('Test reviewer');
  await confirm(page, 'The source describes a trial.');
  await saved(page, /Correction saved/);
  assert.notEqual(await current(page), original);
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].object.id, claim.id),
    claim.object.id,
  );
  await start(page, 'Approve');
  await confirm(page, 'The report identifies this trial.');
  await saved(page, /Approved/);
  assert.match(await page.locator('#review-title').innerText(), /Garden group/);
  await page.setViewportSize({ width: 360, height: 760 });
  await fits(page);
  await start(page, 'Reject');
  await fits(page);
  await confirm(page, 'The group is not identified.');
  await saved(page, /Rejected/);
  assert.match(await page.locator('#review-title').innerText(), /No pending entity matches/);
  await page.reload();
  await page.locator('#review-browse').click();
  await page.locator('#review-history').click();
  assert.match(await page.locator('#review-details').innerText(), /The group is not identified/);
  await page.locator('#review-details').getByRole('button', { name: 'Open pinned source' }).click();
  assert.equal(await page.locator('#reader-panel mark').textContent(), claim.evidence[0].quote);
  await page.locator('#back-selection').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'review');
  assert.match(await page.locator('#review-title').innerText(), /Garden group/);
  await page.setViewportSize({ width: 1400, height: 900 });
  const projected = await page.evaluate((key) => {
    const model = knotLibrary.index.model;
    return {
      claim: model.claims[key],
      reviews: model.identity_reviews.map((event) => event.action),
    };
  }, claim.id);
  assert.deepEqual(projected.reviews, ['correct', 'accept', 'reject']);
  assert.equal(projected.claim.subject.id, claim.subject.id);
  assert.equal(projected.claim.object.id, trial);
  assert.equal(projected.claim.object.label, 'Rainwater trial');
  assert.equal(projected.claim.object.original_label, 'Rainwater experiment');
  assert.equal(projected.claim.status, 'Unreviewed');
}

/** @param {BrowserSession} session */
async function conflictingTabs({ page, context }) {
  await page.locator('#review-claims').click();
  await page.locator('.review-row').filter({ hasText: 'Garden group' }).click();
  const target = await current(page);
  const second = await context.newPage();
  try {
    await second.goto(page.url());
    await start(second, 'Approve');
    await second.locator('#review-dialog').getByLabel('Reviewer').fill('Another reviewer');
    await start(page, 'Reject');
    await page.locator('#review-dialog').getByLabel('Reviewer').fill('Test reviewer');
    await confirm(page, 'This is not a supported relationship.');
    await saved(page, /Rejected/);
    await confirm(second, 'A stale decision.');
    const dialog = second.locator('#review-dialog');
    await dialog.getByText(/dataset changed/).waitFor();
    assert.equal(await dialog.getByLabel('Reason for this decision').isEditable(), false);
    assert.equal(
      await dialog.getByLabel('Reason for this decision').inputValue(),
      'A stale decision.',
    );
    await dialog.getByRole('button', { name: 'Refresh queue' }).click();
    await second.getByText('Already reviewed', { exact: true }).waitFor();
    assert.equal(await second.locator('#review-actions button').count(), 0);
    await second.getByRole('link', { name: 'See decision' }).click();
    assert.match(
      await second.locator('#review-details').innerText(),
      /not a supported relationship/,
    );
    await second
      .locator('#review-details')
      .getByRole('button', { name: 'Open pinned source' })
      .click();
    assert.match(await second.locator('#reader-panel mark').textContent(), /rainwater experiment/);
    assert.deepEqual(
      await page.evaluate(
        (key) =>
          knotLibrary.index.model.reviews
            .filter((entry) => entry.target === key)
            .map((entry) => entry.action),
        target,
      ),
      ['reject'],
    );
  } finally {
    await second.close();
  }
}

/** @param {BrowserPage} page */
async function consecutiveApprovals(page) {
  const query = page.locator('#review-search');
  await query.fill('Rainwater');
  const rows = page.locator('.review-row');
  const targets = await rows.evaluateAll((buttons) =>
    buttons.map((button) => button.getAttribute('data-target')),
  );
  assert.ok(targets.length >= 3);
  await rows.first().click();
  const original = await page.evaluate(() => knotLibrary.index.model.manifest.fingerprint);
  let reads = 0;
  await page.route('**/api/snapshot', (route) => {
    reads++;
    return route.continue();
  });
  for (const [position, target] of targets.slice(0, 2).entries()) {
    assert.equal(await current(page), target);
    const quote = await page.locator('#review-details blockquote').first().textContent();
    await start(page, 'Approve');
    await confirm(page, 'Checked the rainwater record.');
    await saved(page, /Approved/);
    assert.equal(await current(page), targets[position + 1]);
    assert.equal(await query.inputValue(), 'Rainwater');
    const updated = await page.evaluate((key) => {
      const { model, edges } = knotLibrary.index;
      return {
        claim: model.claims[key].status,
        edge: edges.find((edge) => edge.id === key).status,
        latest: model.reviews.at(-1).target,
        quote: model.historical_claims[key].evidence[0].quote,
      };
    }, target);
    assert.deepEqual(updated, { claim: 'Accepted', edge: 'Accepted', latest: target, quote });
  }
  assert.equal(reads, 0, 'Consecutive approvals do not download the Library again');
  await page.unroute('**/api/snapshot');
  const fingerprint = await page.evaluate(() => knotLibrary.index.model.manifest.fingerprint);
  assert.notEqual(fingerprint, original);
  await page.locator('#review-notice a').click();
  assert.match(await page.locator('#review-details').innerText(), /Checked the rainwater record/);
  await page.reload();
  assert.equal(
    await page.evaluate(() => knotLibrary.index.model.manifest.fingerprint),
    fingerprint,
  );
}

/** @param {BrowserPage} page */
async function failedRefresh(page) {
  await page.locator('#review-claims').click();
  const selected = await current(page);
  let sends = 0;
  await page.route('**/api/review', async (route) => {
    sends++;
    // A concurrent external edit can leave us with only the durable receipt.
    const response = await route.fetch();
    const { id, action } = await response.json();
    await route.fulfill({ response, json: { id, action } });
  });
  await page.route('**/api/snapshot', (route) =>
    route.fulfill({ status: 503, json: { error: 'Refresh unavailable' } }),
  );
  await start(page, 'Approve');
  await page.locator('#review-dialog').getByLabel('Reviewer').fill('Test reviewer');
  await confirm(page, 'A saved decision.');
  const dialog = page.locator('#review-dialog');
  await dialog.getByText(/Decision saved. Refresh/).waitFor();
  await page.unroute('**/api/snapshot');
  await dialog.getByRole('button', { name: 'Refresh queue' }).click();
  await saved(page, /Approved/);
  await page.unroute('**/api/review');
  assert.equal(sends, 1);
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].status, selected),
    'Accepted',
  );
}

/** @param {BrowserPage} page */
async function lostReceipt(page) {
  const target = await current(page);
  let writes = 0;
  await page.route('**/api/review', async (route) => {
    writes++;
    await route.fetch();
    await route.abort('failed');
  });
  await start(page, 'Approve');
  await confirm(page, 'Saved once.');
  const dialog = page.locator('#review-dialog');
  await dialog.getByText(/Could not confirm/).waitFor();
  await dialog.getByRole('button', { name: 'Refresh queue' }).click();
  await page.getByText('Already reviewed', { exact: true }).waitFor();
  await page.unroute('**/api/review');
  assert.equal(writes, 1);
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].status, target),
    'Accepted',
  );
}

/** @param {BrowserPage} page */
async function leaveDuringSave(page) {
  await page.locator('#view-library').click();
  const previous = page.url();
  await page.locator('#view-review').click();
  await page.locator('#review-claims').click();
  const target = await current(page);
  await page.route(
    '**/api/review',
    async (route) => {
      const response = await route.fetch();
      await page.waitForFunction(() => knotLibrary.selection.view === 'idle');
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  await start(page, 'Approve');
  const pending = page.waitForRequest('**/api/review');
  await confirm(page, 'Confirmed before leaving Review.');
  await pending;
  await page.goBack();
  await page.goBack();
  await page.waitForURL(previous);
  await page.locator('#view-idle').click();
  await page.waitForFunction(() =>
    document.getElementById('authoring-status').textContent.includes('Decision saved'),
  );
  assert.equal(await page.evaluate(() => knotLibrary.selection.view), 'idle');
  await page.locator('#idle-exit').click();
  await page.waitForURL(previous);
  await page.locator('#refresh-library').click();
  await page.getByText('Library refreshed.', { exact: true }).waitFor();
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].status, target),
    'Accepted',
  );
}

/** @param {BrowserPage} page */
async function checkDemoReview(page) {
  const target = await current(page);
  await start(page, 'Approve');
  await page.locator('#review-dialog').getByLabel('Reviewer').fill('Example reviewer');
  await confirm(page, 'Checked the example source.');
  await saved(page, /Approved/);
  await page.reload();
  assert.equal(
    await page.evaluate((key) => knotLibrary.index.model.claims[key].status, target),
    'Accepted',
  );
}

/** @param {string} engine */
async function checkReviewEditing(engine) {
  const folder = await artifacts('knot-review-');
  fixture(folder, 'review');
  await withServer(folder, (url) =>
    withBrowser(
      engine,
      { reducedMotion: 'reduce', viewport: { width: 1400, height: 900 } },
      async (session) => {
        const { page } = session;
        await page.goto(url);
        assert.equal(await page.locator('#new-note').isVisible(), true);
        await page.locator('#view-review').click();
        assert.deepEqual(await page.locator('#review-actions button').allTextContents(), [
          'Approve',
          'Correct',
          'Reject',
        ]);
        await page.screenshot({ path: path.join(folder, 'review.png') });
        await correctRelationship(page, folder);
        await identityDecisions(page, folder);
        await conflictingTabs(session);
        await consecutiveApprovals(page);
        await failedRefresh(page);
        await lostReceipt(page);
        await leaveDuringSave(page);
      },
      new URL(url).origin,
    ),
  );
  console.log(
    'Owner relationship and entity reviews, conflicts and retries passed. Artifacts: ' + folder,
  );
}
module.exports = { checkDemoReview, checkReviewEditing };
