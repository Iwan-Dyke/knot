/* Build connected questions using only the public garden and the offline controls. */
const assert = require('node:assert/strict');

/** @param {BrowserPage} page */
async function editPreset(page) {
  const rows = page.locator('.question-row');
  const claims = () => rows.evaluateAll((items) => items.map((item) => item.dataset.claim));
  await page.locator('[data-ask="decisions"]').click();
  const before = await claims();
  await page.locator('#question-edit').press('Enter');
  assert.equal(await page.locator('.query-condition').count(), 3);
  assert.deepEqual(await claims(), before, 'The preset can be edited without changing its answer');
  const drop = page.getByRole('button', { name: 'Remove step 2' });
  await drop.click();
  const picker = page.locator('#question-picker');
  assert.match(await picker.innerText(), /1 dependent condition/);
  await page.keyboard.press('Escape');
  assert.equal(await rows.count(), 3);
  await drop.click();
  await picker.getByRole('button', { name: 'Remove conditions' }).click();
  assert.equal(await rows.count(), 1);
  assert.equal(await page.locator('.query-condition').count(), 1);
  await page.goBack();
  await page.locator('#build-target-1').waitFor();
  assert.deepEqual(await claims(), before);
  await page.locator('#question-clear').click();
  assert.equal(await rows.count(), 9);
}

/** @param {BrowserPage} page */
async function connectClaims(page) {
  const picker = page.locator('#question-picker');
  /** @param {RegExp} name */
  const choose = (name) => picker.getByRole('button', { name }).press('Enter');
  await page.locator('#build-subject').press('Enter');
  await choose(/Any Project.*4 claims/);
  await page.locator('#build-predicate').press('Enter');
  await choose(/depends on/);
  await page.locator('#build-object').press('Enter');
  await choose(/Any Tool/);
  await page.locator('#build-add').press('Enter');
  const from = picker.getByRole('combobox', { name: 'Continue from' });
  assert.equal(await from.inputValue(), '1');
  assert.match(await from.locator('option:checked').textContent(), /Rainwater tank/);
  await choose(/Incoming.*depends on/);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'build-target-0');
  await page.keyboard.press('Enter');
  await choose(/Any Action/);
  const rows = page.locator('.question-row');
  assert.equal(await rows.count(), 2);
  assert.match(await page.locator('#build-verb-0').innerText(), /←/);
  assert.match(
    await rows.nth(1).innerText(),
    /Rainwater trial.*depends on.*Rainwater tank/s,
    'The result keeps the asserted direction when the search follows it backwards',
  );
  await page.locator('#build-add').click();
  await from.selectOption('0');
  await choose(/Outgoing.*relates to/);
  await page.locator('#build-target-1').click();
  await choose(/Any Concept/);
  assert.equal(await page.locator('#question-count').innerText(), '2 matches · 3 passages');
  assert.equal(await rows.count(), 6);
  assert.match(await rows.nth(2).innerText(), /Accepted/);
  assert.match(await rows.last().innerText(), /Inferred/);
  await rows.last().press('Enter');
  const pin = page.locator('#answer-evidence .inline-pin > blockquote');
  const quote = await pin.textContent();
  await page.getByRole('button', { name: 'Open pinned source' }).click();
  assert.equal(await page.locator('#reader-panel mark').textContent(), quote);
  await page.locator('#back-selection').click();
  await pin.waitFor();
  assert.equal(await rows.last().getAttribute('aria-expanded'), 'true');
  assert.equal(await pin.textContent(), quote);
}

/**
 * @param {BrowserPage} page
 * @param {(page:BrowserPage, name:RegExp)=>Promise<string>} download
 */
async function checkBuilder(page, download) {
  await editPreset(page);
  await connectClaims(page);
  const count = page.locator('#question-count');
  const link = page.url();
  await page.locator('[data-ask="shared"]').click();
  await page.locator('[data-ask="claims"]').click();
  assert.equal(page.url(), link, 'Checking the evidence preset preserves the connected query');
  const file = await download(page, /Save question/);
  assert.match(file, /\?node2 <urn:knot:vocab:dependsOn> \?node1/);
  assert.match(file, /\?node0 <urn:knot:vocab:relatedTo> \?node3/);
  const data = JSON.parse(await download(page, /JSON data/));
  assert.equal(data.rows.length, 6);
  assert.match(data.question, /Any Project.*Any Tool.*Any Action.*Any Concept/);
  await page.reload();
  await page.locator('#build-target-1').waitFor();
  assert.equal(await count.innerText(), '2 matches · 3 passages');
  await page.getByRole('button', { name: 'Remove step 2' }).click();
  assert.equal(
    await page.locator('#build-target-0').innerText(),
    'Any Concept',
    'A sibling survives removal',
  );
  assert.equal(await count.innerText(), '2 matches · 2 passages');
  await page.locator('#question-file').setInputFiles({
    name: 'connected.rq',
    mimeType: 'text/plain',
    buffer: Buffer.from(file),
  });
  await page.locator('#build-target-1').waitFor();
  assert.equal(page.url(), link);
  await page.locator('#build-review').click();
  const picker = page.locator('#question-picker');
  assert.match(await picker.innerText(), /every step/);
  await picker.getByRole('combobox', { name: 'Review', exact: true }).selectOption('Accepted');
  await picker.getByRole('button', { name: 'Apply' }).click();
  assert.match(
    await page.locator('#question-results').innerText(),
    /No matches for all conditions/,
  );
  await page.goBack();
  await page.getByText('2 matches · 3 passages', { exact: true }).waitFor();
  await page.locator('#view-idle').click();
  await page.locator('#idle-exit').click();
  await page.locator('#build-target-1').waitFor();
  assert.equal(page.url(), link);
}

/** @param {BrowserPage} page */
async function checkNarrowBuilder(page) {
  await page.locator('#question-choice').selectOption('dependencies');
  await page.locator('#question-edit').click();
  await page.locator('#build-add').click();
  await page
    .locator('#question-picker')
    .getByRole('button', { name: /Incoming.*depends on/ })
    .click();
  await page.locator('#build-verb-0').click();
  const editor = page.getByRole('dialog', { name: 'Edit condition' });
  await editor.getByRole('combobox', { name: 'Continue from' }).selectOption('0');
  await editor.getByRole('button', { name: /Outgoing.*relates to/ }).click();
  // Both the trial and the project have dependencies and related claims.
  assert.equal(await page.locator('#question-count').innerText(), '4 matches · 5 passages');
  const picker = page.locator('#question-picker');
  await page.locator('#build-subject').click();
  await picker.getByRole('button', { name: /Any Project/ }).click();
  await page.locator('#build-target-0').click();
  await picker.getByRole('button', { name: /Any Concept/ }).click();
  const count = await page.locator('#question-count').innerText();
  assert.equal(count, '2 matches · 2 passages');
  await page.getByRole('button', { name: 'Hide query' }).click();
  assert.equal(await page.locator('#question-builder').isVisible(), false);
  await page.getByRole('button', { name: 'Open pinned source' }).click();
  await page.locator('#back-selection').click();
  const show = page.getByRole('button', { name: 'Show query' });
  await show.waitFor();
  assert.equal(await page.locator('#question-count').innerText(), count);
  await show.click();
  assert.equal(await page.locator('.query-condition').count(), 2);
}
module.exports = { checkBuilder, checkNarrowBuilder };
