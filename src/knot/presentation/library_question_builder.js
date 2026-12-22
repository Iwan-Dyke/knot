/* A visual query is a set of connected, directed claims. Reuse the term
   picker and keep the query itself in the same history as the answers. */
const LibraryQuestionBuilder = (() => {
  const { element, button, byId: $ } = LibraryDOM;
  const { chooseTerm, terms, review, show } = LibraryQuestionPicker;
  const { maxSteps, remove } = LibraryQuestionPattern;

  /** @param {QuestionSpec} spec @param {(next:QuestionSpec)=>void} change
   * @param {QuestionIndex} data @param {LibraryIndex} index @param {Map<string,string>} qualifiers
   * @param {QuestionResult} result
   */
  function render(spec, change, data, index, qualifiers, result) {
    const { choice, options } = terms(index, qualifiers);
    const area = $('question-builder');
    area.replaceChildren();
    const steps = spec.steps || [];
    /** @type {string[]} */
    const description = [];

    /** @param {QuestionSpec} next @param {string} focus */
    function apply(next, focus) {
      change(next);
      const control = document.getElementById(focus);
      control?.focus({ preventScroll: true });
      control?.scrollIntoView({ block: 'nearest' });
    }
    /** @param {string} id @param {string} label @param {string} value @param {()=>void} pick */
    function trigger(id, label, value, pick) {
      const entry = button(value, pick);
      entry.id = id;
      entry.setAttribute('aria-label', label);
      entry.setAttribute('aria-haspopup', 'dialog');
      return entry;
    }
    /** @param {QuestionField} field @param {string} key @param {string} fallback */
    function name(field, key, fallback) {
      if (!key) return fallback;
      if (key.startsWith('@')) return 'Any ' + key.slice(1);
      const example = data.example(field, key);
      return example
        ? choice(field, example).name
        : 'Unavailable ' + fallback.replace(/^Any /, '').toLowerCase();
    }

    /** @param {QuestionField} field @param {string} title */
    function first(field, title) {
      const value = spec[field];
      const id = 'build-' + field;
      const text = name(field, value, 'Any ' + title.toLowerCase());
      return trigger(
        id,
        'Filter by ' + title.toLowerCase() + (value ? ', ' + text : ''),
        text,
        () => {
          const open = { ...spec, [field]: '' };
          const rows = steps.length ? data.plan(open).choices().rows[0] : data.run(open).rows;
          chooseTerm(title, options(field, rows, true), value, (key) =>
            apply({ ...spec, [field]: key }, id),
          );
        },
      );
    }

    /** @param {number} slot */
    function fieldAt(slot) {
      return slot === 0 || steps[slot - 2]?.reverse ? 'subject' : 'object';
    }
    /** @param {number} slot */
    function label(slot) {
      if (slot === 0)
        return spec.subject
          ? 'Start · ' + name('subject', spec.subject, 'Subject')
          : 'Starting subject';
      const key = slot === 1 ? spec.object : steps[slot - 2].target;
      return key
        ? 'Step ' + slot + ' · ' + name(fieldAt(slot), key, 'Result')
        : 'Result of step ' + slot;
    }
    // Name a single binding to make a chain easier to follow. This hint is
    // never a filter and must not be inferred from a truncated result.
    /** @param {number} slot */
    function binding(slot) {
      if (result.partial || !result.rows.length) return label(slot);
      const field = fieldAt(slot);
      const rows = result.rows.filter((row) => row.step === (slot || 1));
      const first = choice(field, rows[0]);
      return rows.every((row) => choice(field, row).key === first.key)
        ? (slot ? 'Step ' + slot : 'Start') + ' · ' + first.name
        : label(slot);
    }
    /** @param {number} i */
    function relationship(i) {
      const current = steps[i];
      const prefix = { ...spec, steps: steps.slice(0, i) };
      const { nodes } = data.plan(prefix).choices();
      const source = element('label', 'Continue from');
      const select = element('select');
      for (const [slot, keys] of nodes.entries()) {
        const only = keys.size === 1 && keys.values().next().value;
        let title = label(slot);
        if (only) {
          const value = name(fieldAt(slot), only, 'Result');
          title = (slot === 0 ? 'Start' : 'Step ' + slot) + ' · ' + value;
        }
        select.add(new Option(title, String(slot)));
      }
      select.value = String(current?.from ?? i + 1);
      source.append(select);
      const choices = () => {
        const keys = nodes[Number(select.value)];
        const rows = data.all.filter((row) => LibraryQuestionPattern.matchesReview(row, spec));
        const outgoing = rows.filter((row) => keys.has(row.claim.subject.id));
        const incoming = rows.filter((row) =>
          keys.has(LibraryQuestionModel.objectKey(row.claim.object)),
        );
        return [
          ...options('predicate', outgoing).map((item) => ({
            ...item,
            key: '>' + item.key,
            name: 'Outgoing → ' + item.name,
          })),
          ...options('predicate', incoming).map((item) => ({
            ...item,
            key: '<' + item.key,
            name: 'Incoming ← ' + item.name,
          })),
        ];
      };
      const selected = current && (current.reverse ? '<' : '>') + current.predicate;
      chooseTerm(
        'relationship',
        choices,
        selected,
        (key) => {
          const next = steps.slice();
          next[i] = {
            ...current,
            from: Number(select.value),
            predicate: key.slice(1),
            reverse: key.startsWith('<'),
          };
          apply({ ...spec, steps: next }, 'build-target-' + i);
        },
        { source, required: true, heading: current ? 'Edit condition' : 'Add a condition' },
      );
    }

    /** @param {number} i */
    function target(i) {
      const step = steps[i];
      const field = fieldAt(i + 2);
      const title = name(field, step.target, 'Any result');
      const id = 'build-target-' + i;
      return trigger(id, 'Result of step ' + (i + 2) + ', ' + title, title, () => {
        const next = steps.slice();
        const open = { ...step };
        delete open.target;
        next[i] = open;
        const rows = data.plan({ ...spec, steps: next }).choices().rows[i + 1];
        chooseTerm('result', options(field, rows, true), step.target, (key) => {
          if (key) open.target = key;
          apply({ ...spec, steps: next }, id);
        });
      });
    }

    /** @param {number} i */
    function discard(i) {
      const remaining = remove(steps, i + 2);
      const accept = () =>
        apply({ ...spec, steps: remaining.length ? remaining : undefined }, 'build-add');
      const extra = steps.length - remaining.length - 1;
      if (!extra) return accept();
      show('Remove step ' + (i + 2) + '?', [
        element(
          'p',
          'This also removes ' +
            extra +
            ' dependent ' +
            (extra === 1 ? 'condition.' : 'conditions.'),
        ),
        button('Remove conditions', () => {
          $('question-picker').close();
          accept();
        }),
        button('Cancel', () => $('question-picker').close()),
      ]);
    }

    /** @param {number} number @param {HTMLElement} start @param {HTMLButtonElement} relation
     * @param {HTMLButtonElement} end @param {boolean} [reverse] */
    function line(number, start, relation, end, reverse = false) {
      const row = element('div', undefined, 'query-condition');
      row.setAttribute('role', 'group');
      row.setAttribute('aria-label', 'Step ' + number);
      const ordinal = element('span', String(number), 'condition-number');
      ordinal.setAttribute('aria-hidden', 'true');
      const from = number === 1 ? start.textContent : label(steps[number - 2].from);
      const verb = relation.textContent;
      description.push(
        from + (reverse ? ' ← ' + verb + ' ← ' : ' → ' + verb + ' → ') + end.textContent,
      );
      relation.classList.add('condition-verb');
      const arrow = element('span', reverse ? '←' : '→', 'condition-arrow');
      arrow.setAttribute('aria-hidden', 'true');
      if (reverse) relation.prepend(arrow);
      else relation.append(arrow);
      row.append(ordinal, start, relation, end);
      if (number > 1) {
        const drop = button('×', () => discard(number - 2));
        drop.className = 'condition-remove';
        drop.title = 'Remove step ' + number;
        drop.setAttribute('aria-label', drop.title);
        row.append(drop);
      }
      area.append(row);
    }

    line(
      1,
      first('subject', 'Subject'),
      first('predicate', 'Relationship'),
      first('object', 'Object or value'),
    );
    for (const [i, step] of steps.entries()) {
      const start = element('span', binding(step.from), 'condition-source');
      const verb = LibraryQuestionModel.verb(step.predicate);
      const direction = step.reverse ? 'Incoming' : 'Outgoing';
      const edit = trigger(
        'build-verb-' + i,
        'Edit step ' + (i + 2) + ', ' + direction + ' ' + verb,
        verb,
        () => relationship(i),
      );
      line(i + 2, start, edit, target(i), step.reverse);
    }
    const actions = element('div', undefined, 'condition-actions');
    if (steps.length + 1 < maxSteps) {
      const add = trigger('build-add', 'Add condition', '+ Add condition', () =>
        relationship(steps.length),
      );
      actions.append(add);
    } else actions.append(element('span', 'Six steps · Use SPARQL for longer queries.'));
    const filters = [spec.review, spec.origin].filter(Boolean).join(' · ');
    const status = trigger(
      'build-review',
      'Filter by review and origin' + (filters ? ', ' + filters : ''),
      filters || 'Review & origin',
      () => review(spec, (next) => apply(next, 'build-review')),
    );
    if (filters) status.className = 'term-set';
    actions.append(status);
    area.append(actions);
    if (filters) description.push(filters);
    return description.join(' · ');
  }
  return { render };
})();
