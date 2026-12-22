/* Only guided questions run in a file. Custom SELECTs require an explicit owner session. */
const LibraryQuestionEditor = (() => {
  const { element, button, byId: $ } = LibraryDOM;
  const { download, answer, csv } = LibraryQuestionFiles;

  /** @param {HTMLTableCellElement} cell @param {SelectTerm | null} term @param {LibraryIndex} index */
  function resultValue(cell, term, index) {
    if (!term) {
      cell.append(element('span', 'Unbound', 'muted'));
      return;
    }
    const { value, type, language, datatype } = term;
    if (type === 'iri') {
      const vocab = 'urn:knot:vocab:';
      const name =
        index.byId.get(value)?.title ||
        index.model.sources[value]?.title ||
        (value.startsWith(vocab) && 'k:' + value.slice(vocab.length));
      if (name) {
        const iri = LibraryDOM.details(name);
        iri.append(element('small', value));
        cell.append(iri);
        return;
      }
    }
    cell.append(document.createTextNode(type === 'blank' ? '_:' + value : value));
    if (language) cell.append(element('small', '@' + language));
    else if (datatype && datatype !== 'http://www.w3.org/2001/XMLSchema#string')
      cell.append(element('small', datatype.replace('http://www.w3.org/2001/XMLSchema#', 'xsd:')));
  }

  /** @param {SelectResult} result @param {LibraryIndex} index */
  function renderTable(result, index) {
    const table = element('table');
    const header = table.createTHead().insertRow();
    for (const name of result.columns) {
      const th = element('th', name);
      th.scope = 'col';
      header.append(th);
    }
    const body = table.createTBody();
    for (const bindings of result.rows) {
      const row = body.insertRow();
      for (const [i, term] of bindings.entries()) {
        const cell = row.insertCell();
        cell.dataset.column = result.columns[i];
        resultValue(cell, term, index);
      }
    }
    return table;
  }

  /** @param {LibraryIndex} index @param {Navigate} navigate */
  function create(index, navigate) {
    const dialog = $('question-query'),
      picker = $('question-picker'),
      text = $('query-text');
    const open = $('question-file'),
      status = $('query-status'),
      output = $('query-output');
    const api = index.model.authoring ? LibraryEditor.client(index.model.authoring) : null;
    const run = $('query-run');
    /** @type {QuestionRequest} */
    let question;
    /** @type {QuestionResult} */
    let result;
    /** @type {string | undefined} */
    let draft;
    let title = '',
      generated = '',
      sequence = 0;
    for (const modal of [dialog, picker]) {
      modal
        .querySelector('.question-dialog-title button')
        .addEventListener('click', () => modal.close());
    }
    $('query-help').textContent = api
      ? 'Run a read-only SELECT on the local dataset. Preview up to 250 rows. Guided answers stay unchanged.'
      : 'Guided questions run offline. For an edited SELECT, save the file and run just query FILE.rq, or open it in knot serve.';
    run.hidden = !api;
    function resetOutput() {
      sequence++;
      run.disabled = false;
      status.textContent = '';
      $('query-csv').hidden = true;
      $('query-csv').onclick = null;
      output.replaceChildren();
      $('query-reset').hidden = text.value === generated;
    }
    /** @param {string} [file] */
    function show(file) {
      if (!dialog.open) dialog.showModal();
      try {
        generated = LibrarySparql.select(question);
        text.value = file ?? draft ?? generated;
        draft = text.value === generated ? undefined : text.value;
        resetOutput();
      } catch {
        generated = '';
        text.value = file || '';
        resetOutput();
        status.textContent =
          'Cannot generate SPARQL for this link. Choose a question from the list.';
      }
      text.setSelectionRange(0, 0);
      text.scrollTop = dialog.scrollTop = 0;
      text.focus({ preventScroll: true });
    }
    dialog.addEventListener('close', () => {
      if (!dialog.open) resetOutput();
    });
    text.addEventListener('input', () => {
      draft = text.value === generated ? undefined : text.value;
      resetOutput();
    });
    $('query-reset').addEventListener('click', () => show(generated));
    $('show-sparql').addEventListener('click', () => show());
    $('query-download').addEventListener('click', () =>
      download('question.rq', text.value, 'application/sparql-query'),
    );
    run.addEventListener('click', async () => {
      if (!api) return;
      const active = ++sequence;
      status.textContent = 'Querying the local dataset…';
      output.replaceChildren();
      run.disabled = true;
      $('query-csv').hidden = true;
      try {
        const rows = await api.query({
          query: text.value,
          expected: index.model.manifest.fingerprint,
        });
        if (sequence !== active) return;
        status.textContent = rows.partial
          ? 'Showing a limited result. Narrow the query to see all rows.'
          : rows.rows.length + ' ' + (rows.rows.length === 1 ? 'row' : 'rows') + ' returned.';
        if (rows.rows.length) {
          $('query-csv').hidden = false;
          $('query-csv').onclick = () => {
            const table = rows.rows.map((row) => row.map((term) => term?.value || ''));
            download('results.csv', csv([rows.columns, ...table]), 'text/csv');
          };
          output.append(renderTable(rows, index));
          output.scrollTop = output.scrollLeft = dialog.scrollTop = 0;
        }
      } catch (cause) {
        if (sequence === active) status.textContent = LibraryEditor.failure(cause).message;
      } finally {
        if (sequence === active) run.disabled = false;
      }
    });
    $('query-open').addEventListener('click', () => open.click());
    $('open-question').addEventListener('click', () => open.click());
    open.addEventListener('change', async () => {
      const file = open.files[0];
      if (!file) return;
      open.value = '';
      const current = question;
      try {
        if (file.size > 65536) throw new Error('Choose a query file of at most 64 KiB.');
        const contents = await file.text();
        if (current !== question || $('questions-panel').hidden) return;
        const route = LibrarySparql.guided(contents);
        if (!route) return show(contents);
        dialog.close();
        navigate(route);
      } catch (cause) {
        if (current !== question || $('questions-panel').hidden) return;
        show();
        status.textContent = cause instanceof Error ? cause.message : 'Could not read this file.';
      }
    });
    $('export-question').addEventListener('click', () => {
      const save = button('Save question · SPARQL (.rq)', () => {
        try {
          download(
            'knot-' + question.ask + '.rq',
            LibrarySparql.select(question),
            'application/sparql-query',
          );
          picker.close();
        } catch {
          picker.close();
          show();
        }
      });
      const controls = [
        save,
        element(
          'p',
          'Open the .rq file in Questions to run it again on a newer snapshot.',
          'metadata',
        ),
      ];
      if (result.rows.length) {
        const formats = [
          ['Markdown report', 'md', 'text/markdown'],
          ['Spreadsheet', 'csv', 'text/csv'],
          ['JSON data', 'json', 'application/json'],
        ];
        controls.push(
          element('h3', result.partial ? 'First 500 matches only' : 'Answers from all pages'),
        );
        for (const [name, format, mime] of formats)
          controls.push(
            button(name + ' (.' + format + ')', () => {
              download(
                'knot-' + question.ask + '.' + format,
                answer(format, title, result, index.model),
                mime,
              );
              picker.close();
            }),
          );
      }
      LibraryQuestionPicker.show('Save & export', controls);
    });
    return {
      dismiss() {
        sequence++;
        if (dialog.open) dialog.close();
        if (picker.open) picker.close();
      },
      /** @param {QuestionRequest} spec @param {QuestionResult} matches @param {string} heading */
      setQuestion(spec, matches, heading) {
        if (JSON.stringify(question) !== JSON.stringify(spec)) draft = undefined;
        question = spec;
        result = matches;
        title = heading;
      },
    };
  }
  return { create };
})();
