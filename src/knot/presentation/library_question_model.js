/* Guided questions over the verified snapshot. Build these indexes on first use only. */
const LibraryQuestionModel = (() => {
  const vocab = 'urn:knot:vocab:';
  /** @type {typeof LibraryQuestionPattern} */
  const patterns =
    typeof module !== 'undefined' && module.exports
      ? require('./library_question_pattern.js')
      : LibraryQuestionPattern;
  const { objectKey, matchesReview } = patterns;

  /** @param {string} predicate */
  function verb(predicate) {
    const name = predicate.split(/[:/#]/).at(-1);
    if (name === 'madeDecision') return 'made';
    if (name === 'decisionAbout') return 'is about';
    if (name === 'relatedTo') return 'relates to';
    return name.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase() || predicate;
  }

  /** @param {EvidencePin} pin */
  function passage(pin) {
    const offset = pin.locator?.characterOffset ?? pin.character_offset;
    if (offset == null) return null;
    return JSON.stringify([pin.revision, String(offset), pin.quote]);
  }

  /** @param {QuestionChoice[]} choices @param {string} search */
  function findChoices(choices, search) {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return choices;
    const words = query.split(/\s+/);
    const exact = [],
      other = [];
    for (const item of choices) {
      const terms = [item.name, item.key, ...(item.hints || [])].map((v) => v.toLocaleLowerCase());
      if (terms.includes(query)) exact.push(item);
      else if (words.every((word) => terms.some((term) => term.includes(word)))) other.push(item);
    }
    return exact.concat(other);
  }

  /** @param {QuestionRow[]} rows */
  function sharedPassages(rows) {
    const seen = new Map();
    const shared = new Set();
    for (const { claim, pins } of rows) {
      for (const pin of pins) {
        const key = passage(pin);
        if (!key) continue;
        if (seen.has(key) && seen.get(key) !== claim.id) shared.add(key);
        else seen.set(key, claim.id);
      }
    }
    // A claim can cite several shared passages. Keep all matching pins on a
    // single row, and put claims with the same first shared pin next to it.
    /** @type {Map<string,QuestionRow[]>} */
    const groups = new Map();
    for (const row of citing(rows, (pin) => shared.has(passage(pin)))) {
      const key = passage(row.pins[0]);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    }
    return [...groups.values()].flatMap((group, i) =>
      group.map((row) => ({ ...row, group: i + 1 })),
    );
  }

  /** @param {QuestionRow[]} rows @param {(pin:EvidencePin)=>boolean} include */
  function citing(rows, include) {
    const matches = [];
    for (const { claim, pins } of rows) {
      const selected = pins.filter(include);
      if (selected.length) matches.push({ claim, pins: selected });
    }
    return matches;
  }

  /** @param {Pick<LibrarySnapshot,'claims'|'sources'|'notes'|'query_types'>} model */
  function create(model) {
    const all = Object.values(model.claims)
      .filter(
        (c) =>
          c.lifecycle === 'Active' &&
          ['Accepted', 'Unreviewed'].includes(c.status) &&
          c.evidence.length,
      )
      .map((claim) => ({ claim, pins: claim.evidence }));
    const passages = sharedPassages(all);
    const earlier = citing(all, (pin) => {
      const head = model.notes[model.sources[pin.revision]?.note]?.revision;
      return !!head && head !== pin.revision;
    });
    const dependencies = all.filter((row) => row.claim.predicate === vocab + 'dependsOn');
    const { plan, matches } = patterns.create(all, model.query_types);
    /** @param {QuestionRequest} spec */
    const decisions = (spec) => plan(patterns.preset(spec)).run();
    const paths = decisions({ ask: 'decisions' });

    /** @param {LibraryRoute} route @returns {QuestionRequest} */
    function request(route) {
      const { id, revision, question } = route;
      const context = id
        ? Object.hasOwn(model.notes, id) || revision
          ? 'citing'
          : 'about'
        : 'claims';
      const spec = question || { ask: context };
      if (spec.ask === 'citing') return { ...spec, record: id, revision };
      if (spec.ask === 'about') return { ...spec, record: id };
      return spec;
    }

    /** @param {QuestionRequest} spec @returns {QuestionRow[]} */
    function base(spec) {
      switch (spec.ask) {
        case 'claims':
          return all;
        case 'dependencies':
          return dependencies;
        case 'shared':
          return passages;
        case 'earlier':
          return earlier;
        case 'citing':
          if (!spec.record) return [];
          return citing(all, (pin) => {
            const source = model.sources[pin.revision];
            return (
              (source?.note || pin.revision) === spec.record &&
              (!spec.revision || pin.revision === spec.revision)
            );
          });
        case 'about':
          return all.filter(
            ({ claim }) =>
              claim.subject.id === spec.record ||
              (!claim.object.literal && claim.object.id === spec.record),
          );
        default:
          return [];
      }
    }

    /** @param {QuestionRequest} spec @returns {QuestionResult} */
    function run(spec) {
      if (spec.ask === 'decisions')
        return spec.subject || spec.object || spec.review || spec.origin ? decisions(spec) : paths;
      if (spec.ask === 'claims' && spec.steps) return plan(spec).run();
      const rows = base(spec);
      if (!spec.subject && !spec.predicate && !spec.object && !spec.review && !spec.origin)
        return { rows, partial: false };
      return {
        rows: rows.filter(
          (row) =>
            matchesReview(row, spec) &&
            matches(spec.subject, row.claim.subject.id) &&
            (!spec.predicate || row.claim.predicate === spec.predicate) &&
            matches(spec.object, objectKey(row.claim.object)),
        ),
        partial: false,
      };
    }

    // Keep a chosen term legible even when other filters leave zero results.
    /** @param {QuestionField} field @param {string} value */
    function example(field, value) {
      return all.find(({ claim }) => {
        if (field === 'predicate') return claim.predicate === value;
        if (field === 'subject') return claim.subject.id === value;
        return objectKey(claim.object) === value;
      });
    }

    return { request, run, example, plan, all };
  }
  return { create, objectKey, passage, verb, findChoices };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryQuestionModel;
