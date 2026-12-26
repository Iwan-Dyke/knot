/* Real public garden data, offline files and the existing loopback owner session. */
const assert = require('node:assert/strict');
const { readFile } = require('node:fs/promises');
const { nextPaint, snapshot } = require('./support.cjs');
const { checkBuilder, checkNarrowBuilder } = require('./question_builder.cjs');

/** @param {BrowserPage} page @param {RegExp} name */
async function download(page, name) {
  await page.locator('#export-question').click();
  const saved = page.waitForEvent('download');
  await page.locator('#question-picker').getByRole('button', { name }).click();
  return readFile(await (await saved).path(), 'utf8');
}

/** @param {LibrarySession} session */
async function sharedEvidence({ page, ids }) {
  const rows = page.locator('.question-row');
  const evidence = page.locator('#answer-evidence');
  await page.locator('[data-ask="shared"]').press('Enter');
  assert.equal(await page.locator('#question-count').innerText(), '2 claims · 1 passage');
  assert.match(await rows.first().innerText(), /Accepted\s*Explicit/);
  assert.match(await evidence.innerText(), /Earlier revision/);
  const quote = await evidence.locator('.inline-pin > blockquote').textContent();
  const position = await rows.last().boundingBox();
  await rows.last().press('Enter');
  assert.equal(
    (await rows.last().boundingBox()).y,
    position.y,
    'Comparing claims keeps the rows together',
  );
  assert.match(await rows.last().innerText(), /Unreviewed\s*Inferred/);
  assert.equal(await evidence.locator('.inline-pin > blockquote').textContent(), quote);
  assert.match(await evidence.innerText(), /no successful outcome/);
  await evidence.getByText('Claim and source details', { exact: true }).click();
  const panel = page.locator('#main-panel');
  await panel.evaluate((el) => (el.scrollTop = el.scrollHeight));
  const before = await panel.evaluate((el) => el.scrollTop);
  const selected = await rows.last().getAttribute('data-claim');
  await evidence.getByRole('button', { name: 'Open pinned source' }).click();
  assert.equal(await page.evaluate(() => knotLibrary.selection.revision), ids.cited_revision);
  assert.equal(await page.locator('#reader-panel mark').textContent(), quote);
  assert.equal(await page.locator('#back-selection').innerText(), '← Questions');
  assert.ok(
    await page.locator('#reader-panel mark').evaluate((mark) => {
      const clip = document.getElementById('main-panel').getBoundingClientRect();
      const button = document.getElementById('back-selection').getBoundingClientRect();
      return (
        button.top >= clip.top &&
        button.bottom < mark.getBoundingClientRect().top &&
        mark.getBoundingClientRect().top < clip.bottom
      );
    }),
    'The return action and quotation are both visible on arrival',
  );
  await page.locator('#back-selection').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'questions');
  assert.equal(
    await page.evaluate(() => document.activeElement.getAttribute('data-claim')),
    selected,
  );
  assert.equal(await evidence.locator('details[open]').count(), 1);
  assert.equal(await panel.evaluate((el) => el.scrollTop), before);
  await page.goForward();
  assert.equal(await page.locator('#reader-panel mark').textContent(), quote);
  await page.goBack();
  await page.locator('#view-idle').click();
  assert.equal(await page.evaluate(() => knotLibrary.idle.state.running), false);
  await page.locator('#idle-exit').click();
  await page.waitForFunction(() => knotLibrary.selection.view === 'questions');
  assert.equal(
    await page.locator('.question-row[aria-expanded=true]').getAttribute('data-claim'),
    selected,
  );
  assert.equal(await panel.evaluate((el) => el.scrollTop), before);
}

/** @param {LibrarySession} session */
async function refineAndExport({ page, ids }) {
  const rows = page.locator('.question-row'),
    picker = page.locator('#question-picker');
  await page.locator('[data-ask="claims"]').click();
  await page.getByRole('button', { name: 'Filter by relationship' }).click();
  await picker.getByRole('searchbox').fill('depends');
  await picker.getByRole('button', { name: /depends on/i }).click();
  assert.equal(await rows.count(), 2);
  await page.getByRole('button', { name: 'Filter by subject' }).click();
  await picker.getByRole('button', { name: /rainwater trial/i }).click();
  assert.equal(await rows.count(), 1);
  assert.equal(await page.evaluate(() => knotLibrary.selection.question.subject), ids.trial);
  const direct = page.url();
  await page.getByRole('button', { name: 'Filter by review' }).click();
  await picker.getByRole('combobox', { name: 'Review', exact: true }).selectOption('Accepted');
  await picker.getByRole('button', { name: 'Apply' }).click();
  assert.match(
    await page.locator('#question-results').innerText(),
    /No claims match these filters/,
  );
  assert.match(await page.locator('#question-builder').innerText(), /Rainwater trial/);
  await page.locator('#question-clear').click();
  assert.equal(await rows.count(), 9);
  await page.goto(direct);
  await page.reload();
  await page.locator('#questions-panel').waitFor();
  assert.equal(await rows.count(), 1);
  assert.equal(await page.locator('.map-stage').count(), 0);
  await page.locator('#view-graph').click();
  await page.locator('#view-questions').click();
  assert.equal(page.url(), direct);
  assert.equal(await rows.count(), 1);
  const data = JSON.parse(await download(page, /JSON data/));
  assert.equal(data.rows.length, 1);
  assert.equal(data.rows[0].object_id, ids.tank);
  assert.equal(data.rows[0].subject_id, ids.trial);
  assert.match(await download(page, /Markdown report/), /Rainwater tank being available/);
  assert.match(await download(page, /Spreadsheet/), /urn:knot:vocab:dependsOn/);
  const file = await download(page, /Save question/);
  assert.ok(file.includes('<' + ids.trial + '>'));
  await page.locator('#question-clear').click();
  await page
    .locator('#question-file')
    .setInputFiles({ name: 'trial.rq', mimeType: 'text/plain', buffer: Buffer.from(file) });
  await page.waitForFunction(() => document.querySelectorAll('.question-row').length === 1);
  await page.locator('#show-sparql').click();
  assert.equal(await page.locator('#query-text').inputValue(), file);
  assert.equal(await page.locator('#query-text').evaluate((el) => el.scrollTop), 0);
  assert.equal(await page.locator('#query-run').isVisible(), false);
  await page.keyboard.press('Escape');
  await page.locator('[data-ask="decisions"]').click();
  assert.equal(await rows.count(), 3);
  const path = ['Garden volunteers', 'Trial timing decision', 'Rainwater trial'];
  for (const [i, label] of path.entries()) {
    if (i > 0) await rows.nth(i).press('Enter');
    assert.ok((await rows.nth(i).innerText()).includes(label));
    assert.match(
      await page.locator('#answer-evidence small').first().innerText(),
      new RegExp('Step ' + (i + 1)),
    );
  }
  for (const trigger of ['#show-sparql', '#question-fields button', '#export-question']) {
    await page.locator(trigger).first().click();
    assert.equal(await page.locator('.question-dialog[open]').count(), 1);
    await page.goBack();
    assert.equal(await page.locator('.question-dialog[open]').count(), 0);
    assert.equal(await rows.count(), 1);
    await page.goForward();
    assert.equal(await rows.count(), 3);
  }
}

/** @param {LibrarySession} session */
async function checkQuestions(session) {
  const { page, folder, ids } = session;
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(snapshot(folder, 'demo'));
  await page.locator('.map-stage').waitFor();
  // Python locators count code points. Highlight only the second occurrence,
  // preserving the whole body even when a locator cannot be verified.
  const highlighted = await page.evaluate(() => {
    const source = Object.values(knotLibrary.index.model.sources)[0];
    const body = { text: 'Rain 🌧 Rain', html: {} };
    return [7, 6].map((characterOffset) => {
      const pin = { revision: 'example', quote: 'Rain', locator: { characterOffset } };
      const { article, draw } = LibraryReader.createBody(body, source, () => {}, '', pin);
      draw(true);
      return [
        article.textContent,
        article.querySelector('mark')?.previousSibling?.textContent || '',
      ];
    });
  });
  assert.deepEqual(highlighted, [
    ['Rain 🌧 Rain', 'Rain 🌧 '],
    ['Rain 🌧 Rain', ''],
  ]);
  assert.deepEqual(await page.locator('.app-header nav button').allTextContents(), [
    'Library',
    'Graph',
    'Questions',
    'Review',
    'Idle',
  ]);
  await page.locator('.graph-filters > summary').click();
  await page.locator('#claim-status').selectOption('Accepted');
  await page.locator('#view-questions').press('Enter');
  assert.equal(await page.locator('#view-questions').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'question-title');
  assert.match(await page.locator('#question-title').innerText(), /Community garden project/);
  assert.equal(await page.locator('.question-row').count(), 5, 'Graph filters stay on Graph');
  await page.locator('#view-graph').click();
  assert.equal(await page.locator('#claim-status').inputValue(), 'Accepted');
  await page.locator('#view-questions').click();
  await sharedEvidence(session);
  await refineAndExport(session);
  await checkBuilder(page, download);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto(snapshot(folder) + '#view=library&id=' + encodeURIComponent(ids.garden));
  await page.locator('#view-questions').click();
  assert.match(await page.locator('#question-title').innerText(), /cite.*Community garden plan/);
  assert.equal(await page.locator('.question-row').count(), 2);
  await page.locator('#question-choice').selectOption('dependencies');
  await page.locator('#question-refine').click();
  await page.getByRole('button', { name: 'Filter by object' }).click();
  await page
    .locator('#question-picker')
    .getByRole('button', { name: /Rainwater tank/ })
    .click();
  await page.locator('#question-refine').click();
  await page.getByRole('button', { name: 'Open pinned source' }).click();
  await page.locator('#back-selection').click();
  await page.locator('#questions-panel').waitFor();
  assert.equal(await page.locator('#question-refine').getAttribute('aria-expanded'), 'false');
  await page.locator('#question-refine').click();
  await nextPaint(page);
  await checkNarrowBuilder(page);
  for (const width of [320, 390, 700, 960, 1024, 1440]) {
    await page.setViewportSize({ width, height: 740 });
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      true,
    );
    assert.equal(
      await page.locator('#main-panel').evaluate((el) => el.scrollWidth <= el.clientWidth),
      true,
    );
  }
  await page.goto(snapshot(folder) + '#view=questions&id=' + encodeURIComponent(ids.isolated));
  await page.getByRole('heading', { name: 'No matching claims in this snapshot' }).waitFor();
  await page.getByRole('button', { name: 'See all claims' }).click();
  assert.equal(await page.locator('.question-row').count(), 9);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  session.assertClean();
}

/** @param {EditorSession} session */
async function checkQueryEditor({ page }) {
  await page.locator('#view-questions').click();
  await page.getByRole('heading', { name: 'No source-backed claims yet' }).waitFor();
  await page.locator('#show-sparql').click();
  const query = page.locator('#query-text');
  const custom =
    'SELECT ?note ?title WHERE { GRAPH <urn:knot:note-history> { ?rev <urn:knot:vocab:note> ?note ; <http://www.w3.org/2000/01/rdf-schema#label> ?title } }';
  let requests = 0;
  page.on('request', (request) => {
    if (request.url().endsWith('/api/query')) requests++;
  });
  await page
    .locator('#question-file')
    .setInputFiles({ name: 'notes.rq', mimeType: 'text/plain', buffer: Buffer.from(custom) });
  await page.waitForFunction((text) => LibraryDOM.byId('query-text').value === text, custom);
  assert.equal(requests, 0, 'Opening an edited SELECT never executes it');
  await page.locator('#query-run').click();
  await page.locator('#query-output td').first().waitFor();
  assert.equal(requests, 1);
  assert.match(await page.locator('#query-output').innerText(), /Org account/);
  const term = page.locator('#query-output details').first();
  await term.locator('summary').click();
  assert.match(await term.innerText(), /urn:knot:note:/);
  const csv = page.waitForEvent('download');
  await page.locator('#query-csv').click();
  assert.match(await readFile(await (await csv).path(), 'utf8'), /urn:knot:note:/);
  await query.fill('SELECT ?s WHERE {');
  await page.locator('#query-run').click();
  await page.getByText(/Check the SELECT syntax/).waitFor();
  assert.equal(await page.locator('#query-output td').count(), 0);
  assert.equal(await page.locator('#query-csv').isVisible(), false);
  await query.fill('SELECT ("<img src=x>" AS ?value) WHERE {}');
  await page.locator('#query-run').click();
  await page.locator('#query-output td').first().waitFor();
  assert.equal(await page.locator('#query-output img').count(), 0);
  await page.keyboard.press('Escape');
  await page.locator('#view-library').click();
}
module.exports = { checkQuestions, checkQueryEditor };
