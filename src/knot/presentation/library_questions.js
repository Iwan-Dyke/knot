/* Questions is a separate reading surface. Graph filters and Library search remain untouched. */
const LibraryQuestions = (() => {
  const { element, button, byId: $ } = LibraryDOM;
  const { passage } = LibraryQuestionModel;

  /** @param {number} count @param {string} noun */
  const plural = (count, noun) => count + ' ' + noun + (count === 1 ? '' : 's');

  /** @param {QuestionResult} result @param {boolean} path */
  function summary({ rows, partial, width }, path) {
    const passages = new Set();
    for (const row of rows) for (const pin of row.pins) passages.add(passage(pin) || pin.id || pin);
    const count = path
      ? plural(rows.length / width, 'path')
      : width
        ? rows.length / width + (rows.length === width ? ' match' : ' matches')
        : plural(rows.length, 'claim');
    return (
      (partial ? 'First ' : '') +
      count +
      ' · ' +
      plural(passages.size, 'passage') +
      (partial ? ' · Narrow the question or save the full SPARQL query.' : '')
    );
  }

  /** @param {LibraryIndex} index @param {ReturnType<typeof LibraryReader.create>} reader
   * @param {Navigate} navigate @param {()=>void} save */
  function create(index, reader, navigate, save) {
    const results = $('question-results');
    const editor = LibraryQuestionEditor.create(index, navigate);
    /** @type {QuestionIndex} */
    let data;
    /** @type {Map<string,string>} */
    let qualifiers;
    /** @type {LibraryRoute} */
    let selection;
    /** @type {QuestionState} */
    let state;
    // A visit to another starter should not discard an unfinished query.
    /** @type {QuestionSpec} */
    let builder = { ask: 'claims' };

    /** @param {QuestionSpec} next */
    function change(next) {
      const question = /** @type {QuestionSpec} */ (
        Object.fromEntries(Object.entries(next).filter(([, value]) => value))
      );
      navigate({ ...selection, question });
    }

    /** @param {string} ask */
    function choose(ask) {
      change(ask === 'claims' ? builder : { ask });
    }

    /** @param {QuestionRequest} spec */
    function starters(spec) {
      const nav = $('question-starters'),
        menu = $('question-choice');
      nav.replaceChildren();
      menu.replaceChildren();
      const { id, revision } = selection;
      const record = index.byId.get(id);
      const name =
        (revision && index.model.sources[revision]?.title) || record?.title || 'Unavailable record';
      /** @param {string} ask @param {string} title @param {string} heading @param {string} description */
      function add(ask, title, heading, description) {
        const request = data.request({ ...selection, question: { ask } });
        const { rows, partial } = data.run(request);
        const count = (ask === 'decisions' ? rows.length / 3 : rows.length) + (partial ? '+' : '');
        const current = spec.ask === ask;
        const item = button(title, () => {
          if (!current) choose(ask);
        });
        if (ask !== 'claims') item.append(element('small', count));
        item.dataset.ask = ask;
        item.setAttribute('aria-current', String(current));
        nav.append(item);
        const caption = ask === 'claims' ? title : title + ' (' + count + ')';
        menu.add(new Option(caption, ask, false, current));
        if (current) {
          $('question-title').textContent = heading;
          $('question-description').textContent = description;
        }
      }

      $('question-title').textContent = 'Question unavailable';
      $('question-description').textContent = 'Choose a question to start again.';
      if (id) {
        const note = record?.role === 'note' || !!revision;
        nav.append(element('h3', note ? 'Selected source' : 'Selected subject'));
        if (note)
          add(
            'citing',
            name,
            'Which claims cite “' + name + '”?',
            revision
              ? 'Only citations of this exact revision are included.'
              : 'Includes current and earlier revisions of this note.',
          );
        else
          add(
            'about',
            name,
            'Which claims involve ' + name + '?',
            'This subject can appear on either side of a claim.',
          );
      }
      nav.append(element('h3', 'Explore'));
      add(
        'claims',
        'Build a query',
        'Build a query',
        spec.steps
          ? 'Each match meets every condition. Select a step in the results to check its source.'
          : 'Choose a type, name or relationship. Add a condition to follow a result or narrow the starting subject.',
      );
      const target = index.byId.get(spec.object)?.title;
      add(
        'dependencies',
        'Dependencies',
        target ? 'What depends on ' + target + '?' : 'What depends on what?',
        'Follow a claim from the subject to what it needs.',
      );
      add(
        'decisions',
        'Decision paths',
        'Who made the decision?',
        'Trace each decision to its subject and what that subject needs.',
      );
      nav.append(element('h3', 'Check evidence'));
      add(
        'shared',
        'Shared passages',
        'Which claims share a passage?',
        'Compare claims that cite the same words in the same revision.',
      );
      add(
        'earlier',
        'Earlier revisions',
        'Which claims cite an earlier revision?',
        'Compare the cited passage with the current note to see what changed.',
      );
      menu.add(new Option('Open a saved question…', 'open'));
    }

    $('question-choice').addEventListener('change', () => {
      const menu = $('question-choice');
      if (menu.value !== 'open') return choose(menu.value);
      menu.value = data.request(selection).ask;
      $('question-file').click();
    });
    $('question-clear').addEventListener('click', () =>
      change({ ask: data.request(selection).ask }),
    );
    $('question-edit').addEventListener('click', () =>
      change(LibraryQuestionPattern.preset(data.request(selection))),
    );
    /** @param {boolean} expanded */
    function refineState(expanded) {
      const refine = $('question-refine');
      refine.setAttribute('aria-expanded', String(expanded));
      if (refine.getAttribute('aria-controls') === 'question-builder')
        refine.textContent = expanded ? 'Hide query' : 'Show query';
    }
    $('question-refine').addEventListener('click', () => {
      refineState($('question-refine').getAttribute('aria-expanded') !== 'true');
      save();
    });

    /** @param {QuestionRow} row */
    function resultRow(row) {
      const { claim } = row;
      const entry = button('', () => {
        const selected = entry.getAttribute('aria-expanded') === 'true';
        const position = [...results.querySelectorAll('.question-row')].indexOf(entry);
        inspect(selected ? -1 : position);
        const panel = $('main-panel').getBoundingClientRect();
        const rect = entry.getBoundingClientRect();
        const evidence = results.querySelector('.answer-evidence');
        const end = evidence ? evidence.getBoundingClientRect().top + 140 : rect.bottom;
        if (rect.top < panel.top || end > panel.bottom) entry.scrollIntoView({ block: 'start' });
        save();
      });
      entry.className = 'question-grid question-row';
      entry.dataset.claim = claim.id;
      entry.setAttribute('aria-expanded', 'false');
      /** @param {ClaimEndpoint} endpoint */
      function name(endpoint) {
        const item = element('strong', endpoint.label);
        const qualifier = qualifiers.get(endpoint.id);
        if (qualifier) item.append(element('small', qualifier));
        return item;
      }
      const subject = name(claim.subject);
      if (row.group && rows.at(-1).group > 1)
        subject.prepend(element('span', 'Passage ' + row.group, 'step-number'));
      if (row.step) {
        const step = element('span', 'Step ' + row.step, 'step-number');
        if (row.step === 1)
          step.prepend((selection.question?.steps ? 'Match ' : 'Path ') + row.path + ' · ');
        subject.prepend(step);
      }
      const relationship = element('span', LibraryQuestionFiles.verb(claim), 'answer-verb');
      const value = claim.object.literal
        ? element('strong', claim.object.label)
        : name(claim.object);
      if (claim.object.literal)
        value.append(
          element(
            'small',
            'Value · ' +
              (claim.object.language || claim.object.datatype?.split(/[#/]/).at(-1) || 'literal'),
          ),
        );
      const status = element('span', undefined, 'answer-status');
      const review = element('b', claim.status);
      if (claim.status === 'Accepted') review.className = 'accepted';
      status.append(review, element('small', claim.origin));
      entry.append(subject, relationship, value, status);
      return entry;
    }

    /** @type {QuestionRow[]} */
    let rows;
    let size = 18,
      width = 1;
    /** @param {number} position @param {number[]} [open] */
    function inspect(position, open = []) {
      state.selected = position;
      results.querySelector('.answer-evidence')?.remove();
      const previous = results.querySelector('.question-row[aria-expanded="true"]');
      previous?.setAttribute('aria-expanded', 'false');
      previous?.removeAttribute('aria-controls');
      const entries = results.querySelectorAll('.question-row');
      const selected = entries[position];
      if (!selected) return;
      const start = state.page * size;
      const row = rows[start + position];
      const details = reader.answerEvidence(row);
      details.id = 'answer-evidence';
      details.setAttribute('aria-label', 'Evidence for selected claim');
      details.querySelectorAll('details').forEach((el, i) => {
        el.open = open.includes(i);
      });
      selected.setAttribute('aria-expanded', 'true');
      selected.setAttribute('aria-controls', details.id);
      // Keep short comparisons together so switching claims does not move the
      // next button. Longer groups need the quotation next to the selected row.
      let last = position;
      if (row.path && width <= 3) last += width - 1 - (position % width);
      if (row.group) {
        let first = position;
        while (first > 0 && rows[start + first - 1].group === row.group) first--;
        while (last + 1 < entries.length && rows[start + last + 1].group === row.group) last++;
        if (last - first > 2) last = position;
      }
      entries[last].after(details);
    }

    /** @param {QuestionResult} answer @param {boolean} filtered */
    function display(answer, filtered) {
      rows = answer.rows;
      // Page only between matches so the evidence for each step stays accessible.
      width = answer.width || 1;
      size = Math.floor(18 / width) * width;
      results.replaceChildren();
      if (!rows.length) {
        const empty = element('div', undefined, 'question-empty');
        if (!Object.keys(index.model.claims).length) {
          empty.append(
            element('h2', 'No source-backed claims yet'),
            element(
              'p',
              'Questions uses recorded claims. You can still read notes and follow saved links in Library.',
            ),
            button('Open Library', () => $('view-library').click()),
          );
        } else if (filtered) {
          empty.append(
            element(
              'h2',
              width > 1 ? 'No matches for all conditions' : 'No claims match these filters',
            ),
            element(
              'p',
              width > 1
                ? 'Change a condition or return to your previous step with Back.'
                : 'Clear a filter or choose a different subject or value.',
            ),
          );
        } else {
          empty.append(
            element('h2', 'No matching claims in this snapshot'),
            element(
              'p',
              'Only active, source-backed claims count. A note link alone does not establish a claim.',
            ),
            button('See all claims', () => change({ ask: 'claims' })),
          );
        }
        results.append(empty);
        return;
      }
      state.page = Math.min(state.page, Math.ceil(rows.length / size) - 1);
      LibraryDOM.paged(results, rows, resultRow, {
        size,
        initialPage: state.page,
        onPage: (page) => {
          state.page = page;
          inspect(0);
          const first = results.querySelector('.question-row');
          if (first instanceof HTMLElement) first.focus();
          first.scrollIntoView({ block: 'nearest' });
          save();
        },
      });
      inspect(state.selected, state.expanded);
    }

    /** @param {LibraryRoute} route */
    function render(route) {
      if (!data || dataSource !== index.model.claims) {
        dataSource = index.model.claims;
        data = LibraryQuestionModel.create(index.model);
        qualifiers = LibraryMapLabels.qualifiers(index.byId);
      }
      selection = route;
      state = restored || { page: 0, selected: 0, expanded: [] };
      restored = undefined;
      const spec = data.request(route);
      const filters = [spec.subject, spec.predicate, spec.object, spec.review, spec.origin].filter(
        Boolean,
      ).length;
      const filtered = filters > 0 || !!spec.steps;
      const building = spec.ask === 'claims';
      if (building) builder = spec;
      const empty = !data.all.length;
      starters(spec);
      $('question-clear').hidden = !filtered;
      $('question-clear').textContent = building ? 'Start over' : 'Clear filters';
      $('question-edit').hidden = spec.ask !== 'decisions' && spec.ask !== 'dependencies';
      $('questions-panel').classList.toggle('decision-paths', spec.ask === 'decisions');
      const refine = $('question-refine');
      refine.hidden = empty;
      refine.setAttribute('aria-controls', building ? 'question-builder' : 'question-fields');
      refine.textContent = filtered ? 'Refine (' + filters + ')' : 'Refine';
      refineState(state.refine ?? (building || filtered));
      $('question-fields').hidden = building || empty;
      $('question-builder').hidden = !building || empty;
      const result = data.run(spec);
      let heading = $('question-title').textContent;
      if (building && !empty)
        heading = LibraryQuestionBuilder.render(spec, change, data, index, qualifiers, result);
      else if (!empty) LibraryQuestionPicker.fields(spec, change, data, index, qualifiers);
      $('question-count').textContent = summary(result, spec.ask === 'decisions');
      editor.setQuestion(spec, result, heading);
      display(result, filtered);
    }
    /** @type {LibrarySnapshot['claims']} */
    let dataSource;
    /** @type {QuestionState} */
    let restored;
    return {
      render,
      dismiss: editor.dismiss,
      /** @param {QuestionState} saved */
      restore(saved) {
        restored = saved;
      },
      capture() {
        const expanded = [...results.querySelectorAll('.answer-evidence details')].flatMap(
          (el, i) => (el instanceof HTMLDetailsElement && el.open ? [i] : []),
        );
        return {
          ...state,
          expanded,
          refine: $('question-refine').getAttribute('aria-expanded') === 'true',
        };
      },
    };
  }
  return { create };
})();
