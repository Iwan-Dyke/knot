/* Retain the command-line subsets used for focused browser checks. */
const { artifacts, snapshot, withBrowser } = require('./support.cjs');
const { library } = require('./fixtures.cjs');
const checkLiveNetwork = require('../test_live_network.cjs');
const checkOverview = require('../test_graph_overview.cjs');
const checkContinuousGraph = require('../test_continuous_graph.cjs');
const { checkGraphNotes } = require('./graph_notes.cjs');
const { checkGraphFocus } = require('./graph_focus.cjs');
const { checkReadingJourney } = require('./reading.cjs');
const { checkQuestions } = require('./questions.cjs');
const { checkReview } = require('./review.cjs');
const { checkTree } = require('./folders.cjs');
const { checkThemeFolders } = require('./theme_folders.cjs');
const { checkDenseFocus } = require('./dense.cjs');
const { checkFolders, checkHistory, checkNarrow } = require('./navigation.cjs');
const { checkLayouts, checkReducedMotion } = require('./layouts.cjs');

const viewport = { width: 1500, height: 1000 };

/** @param {LibrarySession} session @param {(session: LibrarySession) => Promise<void>} checkIdle */
async function runJourneys(session, checkIdle) {
  const { context, page, folder, ids, assertClean } = session;
  if (process.argv.includes('--questions-only')) return checkQuestions(session);
  if (process.argv.includes('--review-only')) return checkReview(session);
  if (process.argv.includes('--live-only')) {
    await checkLiveNetwork(context, folder, ids);
    return;
  }
  if (process.argv.includes('--idle-only')) {
    await checkIdle(session);
    return;
  }
  if (!process.argv.includes('--reading-only')) {
    await checkLiveNetwork(context, folder, ids);
    await checkOverview(context, folder, ids);
    await checkContinuousGraph(page, folder, ids);
    await checkGraphNotes(session);
    await checkGraphFocus(session);
    assertClean();
    await page.setViewportSize(viewport);
  }
  if (!process.argv.includes('--map-only')) {
    await checkTree(session);
    await checkThemeFolders(session);
    await checkReadingJourney(session);
    await checkQuestions(session);
    await checkReview(session);
    assertClean();
    if (process.argv.includes('--reading-only')) return;
    await page.setViewportSize(viewport);
    await page.goto('about:blank');
  }
  await page.goto(snapshot(folder));
  await page.waitForFunction(() => window.knotLibrary);
  if (process.argv.includes('--map-only')) {
    await checkDenseFocus(session);
    return;
  }
  await checkFolders(session);
  await checkLayouts(session);
  await checkHistory(session);
  assertClean();
  await checkIdle(session);
  await checkDenseFocus(session);
  await checkReducedMotion(session);
  await checkNarrow(session);
}

/** @param {(session: LibrarySession) => Promise<void>} checkIdle */
async function runLibrary(checkIdle) {
  const folder = await artifacts('knot-library-browser-');
  const ids = library(folder);
  await withBrowser(process.argv[2] || 'chromium', { viewport }, (session) =>
    runJourneys({ ...session, folder, ids }, checkIdle),
  );
  const scope = process.argv.includes('--idle-only')
    ? 'Idle'
    : process.argv.includes('--questions-only')
      ? 'Questions'
      : process.argv.includes('--review-only')
        ? 'Review'
        : 'Graph/Library/Questions/Review';
  console.log('Offline ' + scope + ' browser checks passed. Artifacts: ' + folder);
}

module.exports = { runLibrary };
