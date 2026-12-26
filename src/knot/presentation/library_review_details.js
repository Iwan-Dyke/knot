/* Show exactly what the decision covers, alongside the same pinned evidence as Questions. */
const LibraryReviewDetails = (() => {
  const { element, details, field, link, date, routeLink } = LibraryDOM;
  const { historicalTitle, mentions, recordedPins, outcome } = LibraryReviewModel;

  /**
   * @param {LibraryIndex} index @param {ReturnType<typeof LibraryReader.create>} reader
   * @param {Navigate} navigate @param {(queue:string,target?:string)=>LibraryRoute} route
   */
  function create(index, reader, navigate, route) {
    const { model } = index;
    const title = LibraryDOM.byId('review-title');
    const panel = LibraryDOM.byId('review-details');

    /** @param {string} id @param {string} [label] */
    function record(id, label) {
      const item = index.byId.get(id);
      return item
        ? link({ id, title: label || item.title }, 'library', navigate)
        : element('span', label || id);
    }

    /** @param {EvidencePin[]} pins */
    function citations(pins) {
      if (!pins.length) {
        panel.append(
          element('p', 'No matching source passage is available in this snapshot.', 'metadata'),
        );
        return;
      }
      const section = element('section', undefined, 'answer-evidence');
      for (const pin of pins) {
        const card = reader.citation(pin, { inline: true, highlight: true });
        const source = card.querySelector('small');
        if (source) card.prepend(source);
        section.append(card);
      }
      panel.append(section);
    }

    /** @param {LibraryClaim} claim */
    function relationship(claim) {
      const { subject, object, predicate } = claim;
      title.append(
        record(subject.id, subject.label),
        element('span', ' ' + LibraryQuestionModel.verb(predicate) + ' ', 'review-verb'),
        object.literal ? '“' + object.value + '”' : record(object.id, object.label),
      );
      const context = element('div', undefined, 'review-description');
      const terms = [
        claim.origin,
        object.literal ? 'Value' : 'Relationship',
        predicate.split(/[:/#]/).at(-1),
      ];
      if (object.literal) terms.push(object.language || object.datatype.split('#').at(-1));
      context.append(element('p', terms.join(' · '), 'metadata'));
      if (claim.relationship_label)
        context.append(element('p', 'Shown in Graph as “' + claim.relationship_label + '”.'));
      for (const term of [subject, object]) {
        if (term.original_label || term.original_id) {
          const original = term.original_label || term.label;
          context.append(
            element(
              'p',
              'Source record “' +
                original +
                '” resolves to ' +
                term.label +
                ' · ' +
                (term.original_id || term.id),
              'metadata',
            ),
          );
        }
      }
      panel.append(context, reader.answerEvidence({ claim, pins: claim.evidence }));
      const matches = Object.values(model.identity_proposals || {}).filter((match) =>
        match.claims.includes(claim.id),
      );
      for (const match of matches) {
        const prompt = element('p', undefined, 'review-crosslink');
        prompt.append(
          'Separate entity match · ',
          routeLink(
            match.label + ' → ' + (index.byId.get(match.entity)?.title || match.entity),
            route('identities', match.id),
            navigate,
          ),
        );
        panel.append(prompt);
      }
    }

    /** @param {IdentityProposal} match */
    function identity(match) {
      const target = index.byId.get(match.entity);
      title.append(
        'Does “',
        record(match.source, match.label),
        '” refer to ',
        record(match.entity),
        '?',
      );
      const context = element('div', undefined, 'review-description');
      context.append(element('p', match.rationale));
      // A source declaration projected onto the target is not independent context.
      const declaration = model.entities[match.entity]?.declaration;
      const associated = index.associated.get(match.entity)?.[0];
      const origin = element('p', undefined, 'metadata');
      if (declaration?.id === match.entity)
        origin.append('Declared as ' + declaration.type + ' in ', record(declaration.note));
      else if (associated) origin.append('Associated note · ', record(associated));
      if (origin.childElementCount) context.append(origin);
      if (target) {
        const pair = details('Record identifiers');
        field(pair, 'In the source', match.source);
        field(pair, 'Proposed entity', match.entity);
        context.append(pair);
      } else
        context.append(
          element('p', 'This proposed identifier has no separate Library record yet.', 'metadata'),
          element('p', 'Source record · ' + match.source, 'metadata'),
        );
      panel.append(context);
      citations(mentions(model, match));
      const active = match.claims.filter((key) => model.claims[key]);
      const related = details(
        active.length +
          ' active ' +
          (active.length === 1 ? 'relationship' : 'relationships') +
          ' using this name',
      );
      let selfLink = false;
      for (const key of active) {
        const claim = model.claims[key];
        const text = [
          claim.subject.label,
          LibraryQuestionModel.verb(claim.predicate),
          claim.object.label,
        ].join(' ');
        const line = element('p');
        line.append(
          claim.status === 'Unreviewed'
            ? routeLink(text, route('claims', claim.id), navigate)
            : text,
          ' · ' + claim.status,
        );
        related.append(line);
        if (
          claim.subject.id === match.entity ||
          (!claim.object.literal && claim.object.id === match.entity)
        )
          selfLink = true;
      }
      if (active.length) panel.append(related);
      if (selfLink)
        panel.append(
          element(
            'p',
            'This match would connect a record to itself. Check both ends before approval.',
            'review-warning',
          ),
        );
    }

    /** @param {LibraryReview | IdentityReview} event */
    function history(event) {
      const isIdentity = 'entity' in event;
      const context = element('div', undefined, 'review-description');
      const status = outcome(event.action) + ' by ' + event.reviewer + ' · ' + date(event.time);
      context.append(element('p', status, 'metadata'), element('p', event.reason));
      panel.append(context);
      const provenance = details('Decision details');
      field(provenance, 'Decision', event.id);
      field(provenance, 'Reviewed item', event.target);
      field(provenance, 'Recorded at', event.time);
      if (isIdentity) {
        title.append(event.label, element('span', ' → ', 'review-verb'), record(event.entity));
        field(provenance, 'Source record', event.source);
        field(provenance, 'Previous match', event.previous_entity);
        field(provenance, 'Reviewed entity', event.entity);
        citations(recordedPins(model, event));
        if (model.identity_proposals?.[event.proposal])
          panel.append(
            routeLink('Review corrected match', route('identities', event.proposal), navigate),
          );
      } else {
        const previous = model.historical_claims[event.target];
        title.textContent = historicalTitle(previous);
        field(provenance, 'Original subject', previous.subject);
        field(provenance, 'Predicate', previous.predicate);
        field(provenance, 'Original object', previous.object);
        field(provenance, 'Rationale', previous.rationale);
        const revised = model.historical_claims[event.replacement_id];
        if (revised) {
          const change = element('p');
          change.append(element('strong', 'Replacement '), historicalTitle(revised));
          context.append(change);
          field(provenance, 'Replacement', revised.id);
          field(provenance, 'Replacement rationale', revised.rationale);
          if (model.claims[revised.id]?.status === 'Unreviewed')
            context.append(
              routeLink('Review corrected relationship', route('claims', revised.id), navigate),
            );
        }
        citations(previous.evidence);
      }
      panel.append(provenance);
    }

    /** @param {ReviewItem} item */
    function render(item) {
      if (item.queue === 'claims') relationship(item.claim);
      else if (item.queue === 'identities') identity(item.match);
      else history(item.event);
    }

    /** @param {ReviewItem[]} items @param {ReviewState} [saved] */
    function groups(items, saved) {
      const groups = LibraryReviewModel.byEntity(index, items);
      if (!groups.length) return undefined;
      const state = saved?.groups ?? { query: '', page: 0, pages: new Map() };
      const qualifiers = LibraryMapLabels.qualifiers(index.byId);
      const section = element('section', undefined, 'review-groups');
      section.append(element('h2', 'Pending relationships by entity'));
      const results = element('div');
      /** @param {boolean[]} [expanded] */
      function draw(expanded = []) {
        const query = state.query.trim().toLocaleLowerCase();
        const matches = query
          ? groups.filter(({ record }) =>
              [record.title, record.id, ...(record.aliases || [])].some((value) =>
                value.toLocaleLowerCase().includes(query),
              ),
            )
          : groups;
        let position = 0;
        results.replaceChildren();
        LibraryDOM.paged(
          results,
          matches,
          ({ record, claims }) => {
            const name = [record.title, qualifiers.get(record.id)].filter(Boolean).join(' · ');
            const group = details(name + ' (' + claims.length + ')', expanded[position++]);
            function expand() {
              if (!group.open || group.childElementCount > 1) return;
              LibraryDOM.paged(
                group,
                claims,
                (item) => {
                  const text = item.title + ' ' + item.detail;
                  return routeLink(text, route('claims', item.id), navigate);
                },
                {
                  size: 20,
                  initialPage: state.pages.get(record.id),
                  onPage(page) {
                    state.pages.set(record.id, page);
                    group.querySelector('a')?.focus();
                  },
                },
              );
            }
            group.addEventListener('toggle', expand);
            // Restore the content height before navigation restores the reading position.
            if (group.open) expand();
            return group;
          },
          {
            size: 25,
            initialPage: state.page,
            empty: 'No records match this search.',
            onPage(page) {
              state.page = page;
              results.querySelector('summary')?.focus();
            },
          },
        );
      }
      if (groups.length > 12) {
        const filter = element('input');
        filter.type = 'search';
        filter.value = state.query;
        filter.placeholder = 'Find an entity…';
        filter.setAttribute('aria-label', 'Find an entity');
        filter.addEventListener('input', () => {
          state.query = filter.value;
          state.page = 0;
          draw();
        });
        section.append(filter);
      }
      draw(saved?.open);
      section.append(results);
      panel.append(section);
      return state;
    }
    return { render, groups };
  }
  return { create };
})();
