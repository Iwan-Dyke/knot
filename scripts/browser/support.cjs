/* Playwright lifecycle shared by the Library, editor and legacy viewer journeys. */
const assert = require('node:assert/strict');
const { mkdtemp } = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const playwright = require('playwright');

/** @param {string} prefix */
function artifacts(prefix) {
  return mkdtemp(path.join(os.tmpdir(), prefix));
}

/** @param {string} folder @param {string} name */
function snapshot(folder, name = 'library') {
  return pathToFileURL(path.join(folder, name + '.html')).href;
}

/**
 * Catch errors from every tab, including popups. Offline journeys must not
 * contact a server. The editor may only contact its disposable local server.
 * @param {import('playwright').BrowserContext} context
 * @param {string} [origin]
 */
async function monitor(context, origin) {
  /** @type {string[]} */
  const requests = [];
  /** @type {Error[]} */
  const errors = [];
  context.on('weberror', (event) => errors.push(event.error()));
  await context.route(/^https?:\/\//, (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    requests.push(url.origin);
    return route.abort();
  });
  return () => {
    assert.deepEqual(errors, [], 'No uncaught browser errors');
    assert.deepEqual(requests, [], 'No unexpected network requests');
  };
}

/**
 * @param {string} engine
 * @param {import('playwright').BrowserContextOptions} options
 * @param {(session: BrowserSession) => Promise<void>} run
 * @param {string} [origin]
 */
async function withBrowser(engine, options, run, origin) {
  assert.ok(
    engine === 'chromium' || engine === 'firefox' || engine === 'webkit',
    'Unknown browser',
  );
  const browser = await playwright[engine].launch({ headless: true });
  try {
    const context = await browser.newContext(options);
    const assertClean = await monitor(context, origin);
    const page = await context.newPage();
    try {
      await run({ page, context, assertClean });
    } catch (error) {
      // A page error can leave an expected control missing until Playwright times out.
      try {
        assertClean();
      } catch (browserError) {
        throw new AggregateError([error, browserError], 'Browser journey failed');
      }
      throw error;
    }
    assertClean();
  } finally {
    await browser.close();
  }
}

/** @param {import('playwright').Page} page */
function nextPaint(page) {
  return page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
}

/** @param {unknown} error */
function fail(error) {
  console.error(error);
  process.exitCode = 1;
}

module.exports = { artifacts, fail, nextPaint, snapshot, withBrowser };
