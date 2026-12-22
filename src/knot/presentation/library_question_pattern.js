/* Connected claim patterns. Each condition binds a fresh endpoint to an earlier one. */
const LibraryQuestionPattern = (() => {
  const maxSteps = 6,
    maxMatches = 500;

  /** @param {LibraryClaim['object']} term */
  function objectKey(term) {
    // A literal, an IRI, and a type filter (@Project) have disjoint spellings.
    return term.literal
      ? JSON.stringify([term.value ?? term.id, term.datatype || '', term.language || ''])
      : term.id;
  }

  /** @param {unknown} value @returns {value is QuestionStep[]} */
  function valid(value) {
    return (
      Array.isArray(value) &&
      value.length > 0 &&
      value.length < maxSteps &&
      value.every(
        (step, i) =>
          step &&
          typeof step === 'object' &&
          Object.keys(step).every((key) =>
            ['from', 'predicate', 'target', 'reverse'].includes(key),
          ) &&
          Number.isInteger(step.from) &&
          step.from >= 0 &&
          step.from <= i + 1 &&
          typeof step.predicate === 'string' &&
          step.predicate.length > 0 &&
          (step.target === undefined || typeof step.target === 'string') &&
          (step.reverse === undefined || typeof step.reverse === 'boolean'),
      )
    );
  }

  /** @param {string} text @returns {QuestionStep[] | null} */
  function decode(text) {
    try {
      const steps = JSON.parse(text);
      return valid(steps) ? steps : null;
    } catch {
      return null;
    }
  }

  /** @param {QuestionSpec} spec @returns {QuestionStep[]} */
  function conditions(spec) {
    return [
      { from: 0, predicate: spec.predicate || '', target: spec.object },
      ...(spec.steps || []),
    ];
  }

  /** @param {QuestionSpec} spec @returns {QuestionSpec} */
  function preset(spec) {
    const { subject, object, review, origin } = spec;
    const vocab = 'urn:knot:vocab:';
    if (spec.ask === 'dependencies')
      return { ask: 'claims', subject, predicate: vocab + 'dependsOn', object, review, origin };
    return {
      ask: 'claims',
      subject,
      predicate: vocab + 'madeDecision',
      review,
      origin,
      steps: [
        { from: 1, predicate: vocab + 'decisionAbout' },
        { from: 2, predicate: vocab + 'dependsOn', ...(object ? { target: object } : {}) },
      ],
    };
  }

  /** @param {QuestionStep[]} steps @param {number} slot */
  function remove(steps, slot) {
    // Drop only the dependent subtree. Renumber untouched siblings and their children.
    const slots = new Map([
      [0, 0],
      [1, 1],
    ]);
    const remaining = [];
    for (const [i, step] of steps.entries()) {
      if (i + 2 === slot || !slots.has(step.from)) continue;
      slots.set(i + 2, remaining.length + 2);
      remaining.push({ ...step, from: slots.get(step.from) });
    }
    return remaining;
  }

  /** @param {QuestionRow} row @param {QuestionSpec} spec */
  function matchesReview({ claim }, spec) {
    return (
      (!spec.review || claim.status === spec.review) &&
      (!spec.origin || claim.origin === spec.origin)
    );
  }

  /** @param {QuestionRow[]} all @param {Record<string,string[]>} types */
  function create(all, types = {}) {
    /** @param {string} filter @param {string} key */
    const matches = (filter, key) =>
      !filter || (filter.startsWith('@') ? types[key]?.includes(filter.slice(1)) : filter === key);

    /** @param {QuestionSpec} spec */
    function plan(spec) {
      const steps = conditions(spec);
      /** @type {Map<string,QuestionRow[]>[]} */
      const edges = [];
      const children = Array.from({ length: steps.length + 1 }, () => /** @type {number[]} */ ([]));
      for (const [i, step] of steps.entries()) children[step.from].push(i);
      /** @param {number} slot @param {string} key */
      const supported = (slot, key) => children[slot].every((child) => edges[child].has(key));

      // Work back from the leaves. Reject an endpoint with no match for any
      // required child before enumerating combinations, even in a dense graph.
      for (let i = steps.length - 1; i >= 0; i--) {
        const step = steps[i];
        const group = (edges[i] = new Map());
        for (const row of all) {
          const { claim } = row;
          if (step.predicate && claim.predicate !== step.predicate) continue;
          if (!matchesReview(row, spec)) continue;
          const subject = claim.subject.id,
            object = objectKey(claim.object);
          const source = step.reverse ? object : subject;
          const target = step.reverse ? subject : object;
          if (!matches(step.target, target) || !supported(i + 1, target)) continue;
          if (!group.has(source)) group.set(source, []);
          group.get(source).push(row);
        }
      }
      const roots = [...edges[0].keys()].filter(
        (key) => matches(spec.subject, key) && supported(0, key),
      );
      /** @param {number} i @param {QuestionRow} row */
      const endpoint = (i, { claim }) =>
        steps[i].reverse ? claim.subject.id : objectKey(claim.object);

      // The term picker needs every feasible choice, even beyond the result
      // limit. Walk reachable rows once without expanding parallel paths.
      function choices() {
        const nodes = [new Set(roots)];
        /** @type {QuestionRow[][]} */
        const rows = [];
        for (const [i, step] of steps.entries()) {
          /** @type {Set<string>} */
          const targets = new Set();
          const available = [];
          for (const key of nodes[step.from]) {
            for (const row of edges[i].get(key)) {
              targets.add(endpoint(i, row));
              available.push(row);
            }
          }
          nodes.push(targets);
          rows.push(available);
        }
        return { nodes, rows };
      }

      /** @returns {QuestionResult} */
      function run() {
        /** @type {QuestionRow[]} */
        const rows = [];
        /** @type {QuestionRow[]} */
        const group = [];
        /** @type {string[]} */
        const keys = [];
        let count = 0;
        /** @param {number} i @returns {boolean} */
        function visit(i) {
          if (i === steps.length) {
            if (count === maxMatches) return false;
            count++;
            for (const [j, row] of group.entries()) rows.push({ ...row, path: count, step: j + 1 });
            return true;
          }
          for (const row of edges[i].get(keys[steps[i].from])) {
            keys[i + 1] = endpoint(i, row);
            group[i] = row;
            if (!visit(i + 1)) return false;
          }
          return true;
        }
        for (const key of roots) {
          keys[0] = key;
          if (!visit(0)) return { rows, width: steps.length, partial: true };
        }
        return { rows, width: steps.length, partial: false };
      }
      return { choices, run };
    }
    return { plan, matches };
  }
  return { create, objectKey, conditions, matchesReview, valid, decode, remove, preset, maxSteps };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryQuestionPattern;
