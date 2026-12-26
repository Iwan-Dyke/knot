/* Run the same Python entry points as a checkout, isolated from any owner settings. */
const { execFileSync, spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const python = path.join(root, '.venv/bin/python');

/** @param {string} folder */
function environment(folder) {
  return {
    ...process.env,
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONPATH: ['src', 'tests'].map((name) => path.join(root, name)).join(path.delimiter),
    KNOT_CONFIG: path.join(folder, 'config.json'),
    KNOT_DATA_ROOT: path.join(folder, 'dataset'),
    XDG_CACHE_HOME: path.join(folder, 'cache'),
  };
}

/** @param {string} folder @param {string[]} args */
function fixture(folder, ...args) {
  return execFileSync(python, ['-m', 'support.browser', folder, ...args], {
    cwd: root,
    env: environment(folder),
    encoding: 'utf8',
  });
}

/** @param {string} folder @returns {ExampleIds} */
function library(folder) {
  return JSON.parse(fixture(folder, 'library'));
}

/** @param {string} folder */
function editor(folder) {
  /** @type {EditorIds} */
  const ids = JSON.parse(fixture(folder, 'editor'));
  return {
    ids,
    /** @returns {{note: string}[]} */
    notes: () => JSON.parse(fixture(folder, 'notes')),
    /** @param {string} id @returns {SavedRevision[]} */
    history: (id) => JSON.parse(fixture(folder, 'history', id)),
  };
}

/** @param {import('node:child_process').ChildProcessWithoutNullStreams} server @returns {Promise<string>} */
function serverURL(server) {
  return new Promise((resolve, reject) => {
    let output = '';
    let errors = '';
    const timer = setTimeout(
      () => reject(new Error('Local server did not start: ' + errors)),
      30000,
    );
    server.stderr.on('data', (chunk) => {
      errors += chunk;
    });
    server.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    server.once('exit', () => {
      clearTimeout(timer);
      reject(new Error('Local server exited: ' + errors));
    });
    server.stdout.on('data', (chunk) => {
      output += chunk;
      const found = output.match(/http:\/\/127\.0\.0\.1:\d+\/[^\s]+/);
      if (found) {
        clearTimeout(timer);
        resolve(found[0]);
      }
    });
  });
}

/**
 * @param {string} folder
 * @param {(url:string) => Promise<void>} run
 * @param {{allowReview?:boolean, example?:boolean}} [options]
 */
async function withServer(folder, run, { allowReview, example } = {}) {
  const env = environment(folder);
  const server = spawn(
    python,
    [
      '-m',
      'knot.interfaces.note_cli',
      'serve',
      ...(example ? ['example'] : ['--data-root', env.KNOT_DATA_ROOT]),
      '--no-open',
      ...(allowReview ? ['--allow-review'] : []),
    ],
    { cwd: root, env },
  );
  try {
    await run(await serverURL(server));
  } finally {
    if (server.pid && server.exitCode === null && server.signalCode === null) {
      const exited = once(server, 'exit');
      server.kill('SIGINT');
      await exited;
    }
  }
}

module.exports = { editor, fixture, library, withServer };
