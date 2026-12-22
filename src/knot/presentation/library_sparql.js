/* Portable SELECTs for the guided questions. The CLI and the local editor use the same RDF. */
const LibrarySparql = (() => {
  const routes =
    typeof module !== 'undefined' && module.exports ? require('./library_model.js') : LibraryModel;
  const patterns =
    typeof module !== 'undefined' && module.exports
      ? require('./library_question_pattern.js')
      : LibraryQuestionPattern;
  const marker = '# KNOT Questions v1 ';
  const prefixes = `PREFIX k: <urn:knot:vocab:>
PREFIX prov: <http://www.w3.org/ns/prov#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>`;

  // A bookmark, a saved file and an RDF value can all contain untrusted text.
  /** @param {string} value */
  function iri(value) {
    if (!value || !/^[a-z][a-z0-9+.-]*:[^<>"{}|^\x60\\\s\u0000-\u001f]*$/i.test(value))
      throw new Error('Choose a record or relationship from this snapshot.');
    return '<' + value + '>';
  }

  /** @param {string} key */
  function term(key) {
    if (!key.startsWith('[')) return iri(key);
    const [value, datatype, language] = JSON.parse(key);
    if (
      typeof value !== 'string' ||
      typeof language !== 'string' ||
      typeof datatype !== 'string' ||
      (language && !/^[a-z]+(?:-[a-z0-9]+)*$/i.test(language))
    )
      throw new Error('Choose a value from this snapshot.');
    return (
      JSON.stringify(value) + (language ? '@' + language : datatype ? '^^' + iri(datatype) : '')
    );
  }

  /** @param {QuestionRequest} spec @param {string} claim */
  function status(spec, claim) {
    const suffix = claim === 'claim' ? '' : '_' + claim;
    const review = '?review' + suffix,
      origin = '?origin' + suffix;
    const allowed =
      spec.review === 'Accepted' || spec.review === 'Unreviewed'
        ? 'k:' + spec.review
        : 'k:Accepted k:Unreviewed';
    return (
      `    ?${claim} a k:Assertion ; k:lifecycle k:Active ;
        k:reviewStatus ${review} ; k:origin ${origin} .
    VALUES ${review} { ${allowed} }` +
      (spec.origin
        ? `
    VALUES ${origin} { k:${spec.origin} }`
        : '')
    );
  }

  /** @param {string} variable @param {string} key */
  function restrict(variable, key) {
    if (key.startsWith('@')) {
      const kind = key.slice(1);
      if (!/^[A-Za-z][A-Za-z0-9]*$/.test(kind)) throw new Error('Choose a record type.');
      return `  FILTER EXISTS {
    VALUES ?types { <urn:knot:notes> <urn:knot:metadata> }
    GRAPH ?types { ${variable} a k:${kind} }
  }`;
    }
    return `  VALUES ${variable} { ${term(key)} }`;
  }

  /** @param {QuestionRequest} spec */
  function filters(spec) {
    if (spec.steps) return '';
    const path = spec.ask === 'decisions';
    const lines = [];
    if (spec.subject) lines.push(restrict(path ? '?actor' : '?s', spec.subject));
    if (spec.object) lines.push(restrict(path ? '?dependency' : '?o', spec.object));
    if (spec.predicate) lines.push(`  VALUES ?relation { ${iri(spec.predicate)} }`);
    switch (spec.ask) {
      case 'claims':
        break;
      case 'about':
        lines.push(`  FILTER (?s = ${iri(spec.record)} || ?o = ${iri(spec.record)})`);
        break;
      case 'citing':
        if (spec.revision) lines.push(`  VALUES ?revision { ${iri(spec.revision)} }`);
        if (spec.record !== spec.revision) lines.push(`  FILTER (?note = ${iri(spec.record)})`);
        break;
      case 'shared':
        lines.push(`  FILTER (BOUND(?offset))
  FILTER EXISTS {
    GRAPH <urn:knot:metadata> {
      ?other a k:Assertion ; k:lifecycle k:Active ;
          k:reviewStatus ?state ; prov:wasDerivedFrom ?pin .
      VALUES ?state { k:Accepted k:Unreviewed }
      ?pin k:revision ?revision ; k:quote ?quote ; k:characterOffset ?position .
      FILTER (?other != ?claim && STR(?position) = STR(?offset))
    }
    GRAPH ?other { ?from ?verb ?to }
  }`);
        break;
      case 'earlier':
        lines.push('  FILTER (BOUND(?head) && ?head != ?revision)');
        break;
      case 'dependencies':
        lines.push('  VALUES ?relation { k:dependsOn }');
        break;
      case 'decisions':
        break;
      default:
        throw new Error('Choose a question from this snapshot.');
    }
    return lines.join('\n');
  }

  /** @param {QuestionRequest} spec */
  function pathSteps(spec) {
    return `  GRAPH ?made { ?actor k:madeDecision ?decision }
  GRAPH ?about { ?decision k:decisionAbout ?activity }
  GRAPH ?needs { ?activity k:dependsOn ?dependency }
  GRAPH <urn:knot:metadata> {
${status(spec, 'made')}
${status(spec, 'about')}
${status(spec, 'needs')}
  }
  VALUES ?step { 1 2 3 }
  BIND(IF(?step = 1, ?made, IF(?step = 2, ?about, ?needs)) AS ?claim)
`;
  }

  /** @param {QuestionRequest} spec */
  function joined(spec) {
    if (spec.ask !== 'claims' || !patterns.valid(spec.steps))
      throw new Error('Choose valid connected conditions.');
    const lines = [],
      edges = [],
      numbers = [];
    if (spec.subject) lines.push(restrict('?node0', spec.subject));
    for (const [index, step] of patterns.conditions(spec).entries()) {
      const slot = index + 1;
      const source = '?node' + step.from,
        target = '?node' + slot;
      const [left, right] = step.reverse ? [target, source] : [source, target];
      const relation = step.predicate ? iri(step.predicate) : '?verb';
      edges.push('?edge' + slot);
      numbers.push(slot);
      lines.push(`  GRAPH ?edge${slot} { ${left} ${relation} ${right} }`);
      if (step.target) lines.push(restrict(target, step.target));
    }
    lines.push(
      '  GRAPH <urn:knot:metadata> {',
      ...numbers.map((n) => status(spec, 'edge' + n)),
      '  }',
      '  VALUES ?step { ' + numbers.join(' ') + ' }',
    );
    // Return the actual asserted direction, review and citation for every
    // step. Parallel assertions with identical endpoints keep distinct IDs.
    const edge = edges.reduceRight((rest, name, i) => `IF(?step = ${i + 1}, ${name}, ${rest})`);
    lines.push('  BIND(' + edge + ' AS ?claim)');
    return { where: lines.join('\n') + '\n', keys: edges.join(' ') };
  }

  /** @param {QuestionRequest} spec */
  function select(spec) {
    const { record, revision, ...question } = spec;
    const path = spec.ask === 'decisions';
    if (
      (spec.review && !['Accepted', 'Unreviewed'].includes(spec.review)) ||
      (spec.origin && !['Explicit', 'Inferred'].includes(spec.origin)) ||
      (path && spec.predicate)
    )
      throw new Error('Choose valid question filters.');
    const hash = routes.hash({ view: 'questions', id: record, revision, question });
    const join = spec.steps ? joined(spec) : null;
    const keys = join?.keys || (path ? '?made ?about ?needs' : '');
    const order = join ? join.keys + ' ?step' : path ? '?about ?made ?needs ?step' : '?claim';
    return `${prefixes}

SELECT ${keys ? '?step ' : ''}?subject ?relation ?object ?review ?origin
       ?source ?line ?quote ?rationale ?claim ?revision ?offset ?citation ?s ?o${keys ? ' ' + keys : ''}
WHERE {
${join?.where || (path ? pathSteps(spec) : '')}  GRAPH ?claim { ?s ?relation ?o }
  GRAPH <urn:knot:metadata> {
${status(spec, 'claim')}
    ?claim k:subjectLabel ?subject ; k:objectLabel ?object ;
        k:rationale ?rationale ; prov:wasDerivedFrom ?citation .
    ?citation k:revision ?revision ; k:quote ?quote .
    OPTIONAL { ?citation k:startLine ?line }
    OPTIONAL { ?citation k:characterOffset ?offset }
  }
  OPTIONAL {
    GRAPH <urn:knot:note-history> { ?revision k:note ?note ; rdfs:label ?source }
    GRAPH <urn:knot:notes> { ?note k:currentRevision ?head }
  }
${filters(spec)}
}
ORDER BY ${order} ?citation
${marker}${hash}
`;
  }

  // A file is a shortcut only when it is exactly the SELECT we would generate.
  // Hand-edited queries open as text and always require an explicit run.
  /** @param {string} text */
  function guided(text) {
    // Keep the query itself visible first, including on a narrow screen.
    // Earlier saved files put the same settings comment above the prefixes.
    const lines = text.replaceAll('\r\n', '\n').trimEnd().split('\n');
    if (lines[0].startsWith(marker)) lines.push(lines.shift());
    const settings = lines.at(-1);
    if (!settings.startsWith(marker)) return null;
    const route = routes.route(settings.slice(marker.length));
    if (route.view !== 'questions' || !route.question) return null;
    try {
      const expected = select({ ...route.question, record: route.id, revision: route.revision });
      return expected.trimEnd() === lines.join('\n') ? route : null;
    } catch {
      return null;
    }
  }
  return { select, guided };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibrarySparql;
