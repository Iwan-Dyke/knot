/* Choose a precise RDF term without filling long selects with thousands of labels. */
const LibraryQuestionPicker = (() => {
  const { byId: $, element, button } = LibraryDOM;

  /** @param {string} title @param {HTMLElement[]} controls */
  function show(title, controls) {
    const dialog = $('question-picker');
    $('picker-title').textContent = title;
    $('picker-content').replaceChildren(...controls);
    dialog.showModal();
  }

  /** @param {string} title @param {string[]} options @param {string} value */
  function select(title, options, value) {
    const field = element('label', title);
    const input = element('select');
    for (const entry of ['', ...options])
      input.add(new Option(entry || 'Any ' + title.toLowerCase(), entry));
    input.value = value || '';
    field.append(input);
    return { field, input };
  }

  /** @param {QuestionRequest} spec @param {(question:QuestionSpec)=>void} submit */
  function review(spec, submit) {
    const status = select('Review', ['Accepted', 'Unreviewed'], spec.review);
    const origin = select('Origin', ['Explicit', 'Inferred'], spec.origin);
    const apply = button('Apply', () => {
      $('question-picker').close();
      submit({ ...spec, review: status.input.value, origin: origin.input.value });
    });
    /** @type {HTMLElement[]} */
    const controls = [status.field, origin.field, apply];
    if (spec.steps || spec.ask === 'decisions')
      controls.unshift(element('p', 'These filters apply to every step.', 'metadata'));
    show('Review & origin', controls);
    status.input.focus();
  }

  /**
   * @param {string} title @param {QuestionChoice[] | (()=>QuestionChoice[])} choices @param {string} current
   * @param {(key:string)=>void} choose
   * @param {{heading?:string, source?:HTMLLabelElement, required?:boolean}} [options]
   */
  function chooseTerm(title, choices, current, choose, options = {}) {
    const input = element('input');
    input.type = 'search';
    input.placeholder =
      title.toLowerCase() === 'relationship'
        ? 'Search relationships'
        : 'Search names, aliases and identifiers';
    input.setAttribute('aria-label', 'Find ' + title.toLowerCase());
    const list = element('div', undefined, 'term-choices');
    const count = element('p', undefined, 'metadata');
    count.setAttribute('role', 'status');
    let items = typeof choices === 'function' ? choices() : choices;
    const draw = () => {
      const found = LibraryQuestionModel.findChoices(items, input.value);
      count.textContent = found.length
        ? found.length + ' matching ' + (found.length === 1 ? 'term' : 'terms')
        : items.length
          ? 'No matches. Try another name.'
          : 'No matching terms. Try changing another condition.';
      list.replaceChildren();
      /** @param {QuestionChoice} item */
      function option(item) {
        const entry = button(item.name, () => {
          $('question-picker').close();
          choose(item.key);
        });
        entry.setAttribute('aria-pressed', String(item.key === (current || '')));
        if (item.count)
          entry.append(element('small', item.count + (item.count === 1 ? ' claim' : ' claims')));
        return entry;
      }
      if (!options.required)
        list.append(option({ key: '', name: 'Any ' + title.toLowerCase(), count: 0 }));
      if (found.length)
        LibraryDOM.paged(list, found, option, {
          onPage: () => {
            list.scrollTop = 0;
            list
              .querySelectorAll('button')
              [options.required ? 0 : 1].focus({ preventScroll: true });
          },
        });
      list.scrollTop = 0;
    };
    input.addEventListener('input', draw);
    draw();
    options.source?.addEventListener('change', () => {
      input.value = '';
      if (typeof choices === 'function') items = choices();
      draw();
    });
    /** @type {HTMLElement[]} */
    const controls = [input, count, list];
    if (options.source) controls.unshift(options.source);
    show(options.heading || 'Choose ' + title.toLowerCase(), controls);
    input.focus();
  }

  /** @param {LibraryIndex} index @param {Map<string, string>} qualifiers */
  function terms(index, qualifiers) {
    /** @param {QuestionField} field @param {QuestionRow} row */
    function choice(field, row) {
      const { claim } = row;
      if (field === 'predicate')
        return { key: claim.predicate, name: LibraryQuestionModel.verb(claim.predicate) };
      const term = claim[field];
      if (field === 'object' && claim.object.literal) {
        const value = claim.object;
        const kind = value.language || value.datatype?.split(/[#/]/).at(-1);
        return {
          key: LibraryQuestionModel.objectKey(value),
          name: [value.value ?? value.id, kind].filter(Boolean).join(' · '),
        };
      }
      const record = index.byId.get(term.id);
      return {
        key: term.id,
        name: [record?.title || term.label, qualifiers.get(term.id)].filter(Boolean).join(' · '),
        hints: [
          record?.title || term.label,
          ...(record?.aliases || []),
          ...(record?.entityTypes || []),
        ],
      };
    }
    /** @param {QuestionField} field @param {QuestionRow[]} rows */
    function options(field, rows, includeTypes = false) {
      /** @type {Map<string,QuestionChoice>} */
      const byKey = new Map();
      for (const row of rows) {
        const key =
          field === 'predicate'
            ? row.claim.predicate
            : field === 'subject'
              ? row.claim.subject.id
              : LibraryQuestionModel.objectKey(row.claim.object);
        const existing = byKey.get(key);
        if (existing) existing.count++;
        else byKey.set(key, { ...choice(field, row), count: 1 });
      }
      const items = [...byKey.values()].sort((a, b) => a.name.localeCompare(b.name));
      if (!includeTypes || field === 'predicate') return items;
      /** @type {Map<string,QuestionChoice>} */
      const classes = new Map();
      for (const item of items) {
        for (const type of index.model.query_types?.[item.key] || []) {
          if (!classes.has(type))
            classes.set(type, { key: '@' + type, name: 'Any ' + type, count: 0 });
          classes.get(type).count += item.count;
        }
      }
      return [...classes.values()].sort((a, b) => a.name.localeCompare(b.name)).concat(items);
    }
    return { choice, options };
  }

  /** @param {QuestionRequest} request @param {(question:QuestionSpec)=>void} change
   * @param {QuestionIndex} data @param {LibraryIndex} index @param {Map<string,string>} qualifiers
   */
  function fields(request, change, data, index, qualifiers) {
    const { record, revision, ...spec } = request;
    const area = $('question-fields');
    area.replaceChildren();
    const path = spec.ask === 'decisions';
    const { choice, options } = terms(index, qualifiers);

    /** @param {string} title @param {string} value @param {()=>void} open */
    function control(title, value, open) {
      const trigger = button(value || title, open);
      trigger.setAttribute('aria-haspopup', 'dialog');
      trigger.setAttribute(
        'aria-label',
        'Filter by ' + title.toLowerCase() + (value ? ', ' + value : ''),
      );
      if (value) trigger.className = 'term-set';
      area.append(trigger);
    }

    /** @param {QuestionField} field @param {string} title */
    function term(field, title) {
      const value = spec[field];
      const current = value && data.example(field, value);
      const label = current ? choice(field, current).name : 'Unavailable ' + title.toLowerCase();
      control(title, value && label, () => {
        const open = { ...spec, record, revision, [field]: '' };
        const rows = path
          ? data.plan(LibraryQuestionPattern.preset(open)).choices().rows[
              field === 'subject' ? 0 : 2
            ]
          : data.run(open).rows;
        chooseTerm(title, options(field, rows), value, (key) => change({ ...spec, [field]: key }));
      });
    }
    term('subject', path ? 'Decision maker' : 'Subject');
    if (path) area.prepend(element('span', 'Filter paths'));
    else if (spec.ask === 'dependencies') area.append(element('span', 'Depends on'));
    else term('predicate', 'Relationship');
    term('object', path ? 'Dependency' : 'Object or value');
    control('Review & origin', [spec.review, spec.origin].filter(Boolean).join(' · '), () =>
      review(spec, change),
    );
  }
  return { fields, show, review, chooseTerm, terms };
})();
