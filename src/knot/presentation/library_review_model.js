/* Derive the queue from verified records. No reviewer, draft or search text goes into a URL. */
const LibraryReviewModel = (() => {
  const questions =
    typeof module !== 'undefined' && module.exports
      ? require('./library_question_model.js')
      : LibraryQuestionModel;

  /** @param {string} action */
  function outcome(action) {
    if (action === 'accept') return 'Approved';
    if (action === 'reject') return 'Rejected';
    return 'Corrected';
  }

  /** @param {HistoricalClaim} claim */
  function historicalTitle(claim) {
    return [claim.subject_label, questions.verb(claim.predicate), claim.object_label].join(' ');
  }

  /**
   * Apply a confirmed decision only to the snapshot the reviewer saw. Replace the
   * claims map so Questions and Review both discard their previous indexes.
   * @param {LibrarySnapshot} model @param {ReviewSubmission} sent @param {ReviewReceipt} receipt
   * @returns {LibrarySnapshot | undefined}
   */
  function afterApproval(model, sent, receipt) {
    const { approval } = receipt;
    const { target } = sent;
    if (
      !approval?.manifest?.fingerprint ||
      sent.kind !== 'claim' ||
      sent.action !== 'accept' ||
      receipt.action !== 'accept' ||
      sent.expected !== model.manifest.fingerprint ||
      model.claims[target]?.status !== 'Unreviewed' ||
      approval.event?.id !== receipt.id ||
      approval.event.action !== 'accept' ||
      approval.event.target !== target ||
      approval.historical?.id !== target
    )
      return undefined;
    return {
      ...model,
      manifest: approval.manifest,
      claims: { ...model.claims, [target]: { ...model.claims[target], status: 'Accepted' } },
      relations: model.relations.map((edge) =>
        edge.kind === 'claim' && edge.id === target ? { ...edge, status: 'Accepted' } : edge,
      ),
      reviews: [...model.reviews, approval.event],
      historical_claims: { ...model.historical_claims, [target]: approval.historical },
    };
  }

  /**
   * An acknowledged or uncertain write must never be resubmitted, even if
   * a later read fails with an ordinary validation error.
   * @param {boolean} refreshOnly @param {number | undefined} status
   */
  function requiresRefresh(refreshOnly, status) {
    return refreshOnly || status === 409 || !status || status >= 500;
  }

  /** @param {LibraryIndex} index */
  function queues(index) {
    const { model, byId } = index;
    /** @type {ReviewItem[]} */
    const claims = [];
    /** @type {ReviewItem[]} */
    const identities = [];
    /** @type {Extract<ReviewItem, {queue:'history'}>[]} */
    const history = [];
    /** @param {string} id */
    const name = (id) => byId.get(id)?.title || id;
    for (const claim of Object.values(model.claims)) {
      if (claim.status !== 'Unreviewed' || claim.lifecycle !== 'Active' || !claim.evidence.length)
        continue;
      const { subject, predicate, object, id } = claim;
      const title = subject.label;
      const detail =
        questions.verb(predicate) +
        ' ' +
        (object.literal ? '“' + object.value + '”' : object.label);
      const search = [
        title,
        detail,
        id,
        subject.id,
        object.id,
        predicate,
        claim.relationship_label,
        claim.origin,
        ...claim.evidence.map((pin) => model.sources[pin.revision]?.title),
        ...(byId.get(subject.id)?.aliases || []),
        ...(!object.literal ? byId.get(object.id)?.aliases || [] : []),
      ]
        .join(' ')
        .toLocaleLowerCase();
      claims.push({ id, queue: 'claims', claim, title, detail, search });
    }
    for (const match of Object.values(model.identity_proposals || {})) {
      const title = match.label,
        detail = 'Possible match · ' + name(match.entity);
      const search = [
        title,
        detail,
        match.source,
        match.entity,
        match.id,
        model.sources[match.revision]?.title,
      ]
        .join(' ')
        .toLocaleLowerCase();
      identities.push({ id: match.id, queue: 'identities', match, title, detail, search });
    }
    /** @type {(LibraryReview | IdentityReview)[]} */
    const events = [...model.reviews, ...(model.identity_reviews || [])];
    for (const event of events) {
      const title =
        'entity' in event
          ? event.label + ' → ' + name(event.entity)
          : historicalTitle(model.historical_claims[event.target]);
      const detail = outcome(event.action) + ' · ' + event.reviewer;
      const search = [title, detail, event.reason, event.id, event.target]
        .join(' ')
        .toLocaleLowerCase();
      history.push({ id: event.id, queue: 'history', event, title, detail, search });
    }
    history.sort((a, b) => Date.parse(b.event.time) - Date.parse(a.event.time));
    return { claims, identities, history };
  }

  /** @param {LibraryIndex} index @param {ReviewItem[]} items */
  function byEntity(index, items) {
    /** @type {Map<string,ReviewItem[]>} */
    const related = new Map();
    for (const item of items) {
      if (item.queue !== 'claims') continue;
      const { subject, object } = item.claim;
      const ids = new Set(object.literal ? [subject.id] : [subject.id, object.id]);
      for (const id of ids) {
        if (index.byId.get(id)?.role !== 'entity') continue;
        if (!related.has(id)) related.set(id, []);
        related.get(id).push(item);
      }
    }
    return index.records
      .filter((record) => related.has(record.id))
      .map((record) => ({ record, claims: related.get(record.id) }));
  }

  /** @param {ReviewItem[]} items @param {string} query */
  function filtered(items, query) {
    const words = query.trim().toLocaleLowerCase().split(/\s+/);
    return query.trim()
      ? items.filter((item) => words.every((word) => item.search.includes(word)))
      : items;
  }

  /** @param {ReviewItem[]} items @param {LibraryRoute} route @param {LibrarySnapshot} [model] */
  function initial(items, route, model) {
    if (route.review?.target) return items.find((item) => item.id === route.review.target);
    if (route.id && !route.review) {
      const contextual = items.find(
        (item) =>
          item.queue === 'claims' &&
          (item.claim.subject.id === route.id ||
            (!item.claim.object.literal && item.claim.object.id === route.id) ||
            item.claim.evidence.some(
              (pin) =>
                pin.revision === route.revision ||
                pin.revision === route.id ||
                (!route.revision && model?.sources[pin.revision]?.note === route.id),
            )),
      );
      if (contextual) return contextual;
    }
    return items[0];
  }

  /** @param {LibrarySnapshot} model @param {IdentityProposal} match */
  function mentions(model, match) {
    /** @type {Map<string,EvidencePin>} */
    const pins = new Map();
    for (const key of match.claims) {
      const claim = model.claims[key] || model.historical_claims[key];
      for (const pin of claim.evidence) if (pin.revision === match.revision) pins.set(pin.id, pin);
    }
    return [...pins.values()];
  }

  /** @param {LibrarySnapshot} model @param {IdentityReview} event */
  function recordedPins(model, event) {
    const ids = new Set(event.citations);
    /** @type {EvidencePin[]} */
    const pins = [];
    for (const claims of [model.claims, model.historical_claims]) {
      for (const claim of Object.values(claims)) {
        for (const pin of claim.evidence) if (ids.delete(pin.id)) pins.push(pin);
        if (!ids.size) return pins;
      }
    }
    return pins;
  }

  return {
    queues,
    byEntity,
    filtered,
    initial,
    historicalTitle,
    outcome,
    mentions,
    recordedPins,
    afterApproval,
    requiresRefresh,
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryReviewModel;
