/* Pins, review history and claim details shared by the reader and graph inspector. */
const LibraryEvidence = (() => {
  const { element, button, details, field, badge, local } = LibraryDOM;
  /**
   * @param {LibrarySnapshot} model
   * @param {Navigate} navigate
   * @param {RecordLink} recordLink
   */
  function create(model, navigate, recordLink) {
    /**
     * @param {EvidencePin} pin
     * @param {{expanded?:boolean;inline?:boolean;highlight?:boolean}} [options]
     */
    function citation(pin, { expanded = false, inline = false, highlight = false } = {}) {
      const source = model.sources[pin.revision],
        card = inline ? element('div') : details(source?.title || pin.revision, expanded);
      card.className = inline ? 'inline-pin' : 'evidence-card';
      card.append(element('blockquote', pin.quote));
      if (source) {
        const provenance = details('Revision, hashes and paths');
        const metadata = inline ? provenance : card;
        field(metadata, 'Original author', source.author);
        field(provenance, 'Revision', pin.revision);
        field(provenance, 'Snapshot SHA-256', source.sha256);
        field(provenance, 'Text SHA-256', source.text_sha256);
        field(provenance, 'Source path', source.snapshot);
        field(provenance, 'Evidence text path', source.text_path);
        const locator = pin.locator || {
          characterOffset: pin.character_offset,
          startLine: pin.start_line,
        };
        if (locator.startLine != null && locator.characterOffset != null)
          field(
            metadata,
            'Line ' + locator.startLine + ' · Character offset',
            locator.characterOffset,
          );
        field(provenance, 'Locator', JSON.stringify(locator));
        card.append(
          button('Open pinned source', () =>
            navigate({
              view: 'library',
              id: source.note || pin.revision,
              revision: pin.revision,
              ...(highlight && pin.id ? { pin: pin.id } : {}),
            }),
          ),
        );
        if (inline) {
          const line = locator.startLine == null ? '' : ' · Line ' + locator.startLine;
          card.append(element('small', (source.title || pin.revision) + line));
        }
        card.append(provenance);
        if (source.snapshot !== source.text_path)
          card.append(
            element(
              'p',
              'Text is a transcription/extraction; the original binary is not embedded.',
              'metadata',
            ),
          );
      }
      return card;
    }
    /** @param {HTMLElement} card @param {QuestionClaim} claim */
    function appendReviews(card, claim) {
      const events = model.reviews.filter(
        (e) => e.target === claim.id || e.replacement_id === claim.id,
      );
      for (const event of events) {
        const trail = details('Review: ' + event.action);
        field(trail, 'Reviewer', event.reviewer);
        field(trail, 'When', event.time);
        field(trail, 'Reason', event.reason);
        const previous = model.historical_claims[event.target];
        if (previous) {
          field(
            trail,
            'Historical claim',
            `${previous.subject_label} → ${local(previous.predicate)} → ${previous.object_label}`,
          );
          field(trail, 'State', `${local(previous.status)} · ${local(previous.lifecycle)}`);
          field(trail, 'Rationale', previous.rationale);
          previous.evidence.forEach((p) => trail.append(citation(p)));
        }
        if (event.replacement_id) field(trail, 'Replacement', event.replacement_id);
        card.append(trail);
      }
    }

    /** @param {LibraryClaim} claim */
    function claimCard(claim) {
      const card = details(
        `${claim.subject.label} → ${claim.relationship_label || local(claim.predicate)} → ${claim.object.label}`,
      );
      card.className = 'evidence-card';
      card.firstElementChild.append(
        element('br'),
        badge(claim.status),
        badge(claim.origin),
        badge(claim.lifecycle || 'Active'),
      );
      card.append(element('p', claim.rationale));
      appendClaimFields(card, claim);
      for (const account of claim.evidence_accounts || [])
        field(card, 'Evidence qualification', JSON.stringify(account));
      for (const pin of claim.evidence || []) card.append(citation(pin));
      appendReviews(card, claim);
      return card;
    }

    /** @param {HTMLElement} card @param {QuestionClaim} claim */
    function appendClaimFields(card, claim) {
      card.append(recordLink(claim.subject.id));
      if (!claim.object.literal) {
        card.append(document.createTextNode(' → '), recordLink(claim.object.id));
      } else {
        field(card, 'Value', claim.object.value ?? claim.object.id);
        field(card, 'Datatype', claim.object.datatype);
        field(card, 'Language', claim.object.language);
      }
      if (claim.relationship_label) field(card, 'RDF predicate', claim.predicate);
      field(card, 'Assertion', claim.id);
      if (claim.classification)
        field(
          card,
          'Kind/type classification',
          `${claim.kind}: ${claim.classification.status} · ${claim.classification.rationale}`,
        );
      for (const theme of claim.themes || [])
        field(
          card,
          'Theme membership',
          `${theme.label} · ${theme.status || 'Author declared'} (separate from claim review)`,
        );
    }

    /** @param {QuestionRow} row */
    function answerEvidence({ claim, pins, step }) {
      const answer = element('section', undefined, 'answer-evidence');
      const qualification = element('p');
      qualification.append(element('strong', 'Rationale '), claim.rationale);
      const info = details(pins.length === 1 ? 'Claim and source details' : 'Claim details');
      for (const account of claim.evidence_accounts || []) {
        const note = element('p');
        const label =
          account.relationship === 'RepeatedAccount' ? 'Repeated account' : 'Unresolved overlap';
        note.append(element('strong', label + ' '), account.qualification);
        answer.append(note);
        field(info, 'Evidence account', account.id);
        field(info, 'Reviewer', account.reviewer);
      }
      for (const pin of pins) {
        const source = model.sources[pin.revision];
        const note = model.notes[source?.note];
        const earlier = note && note.revision !== pin.revision;
        const card = citation(pin, { inline: true, highlight: true });
        const title = card.querySelector('small');
        if (title) {
          if (pin === pins[0] && step) title.prepend('Step ' + step + ' · ');
          if (note) title.append(earlier ? ' · Earlier revision' : ' · Current revision');
          if (source.author) title.append(' · ' + source.author);
          card.prepend(title);
        }
        const provenance = card.querySelector('details');
        if (pins.length === 1 && provenance) {
          info.append(provenance);
          card.append(info);
        }
        if (pin === pins[0]) card.querySelector('blockquote').after(qualification);
        answer.append(card);
      }
      appendClaimFields(info, claim);
      if (!claim.relationship_label) field(info, 'RDF predicate', claim.predicate);
      appendReviews(info, claim);
      if (pins.length < claim.evidence.length) {
        const more = details('Other citations for this claim');
        for (const pin of claim.evidence)
          if (!pins.includes(pin)) more.append(citation(pin, { highlight: true }));
        info.append(more);
      }
      if (!info.parentNode) answer.append(info);
      return answer;
    }

    return { citation, claimCard, answerEvidence };
  }
  return { create };
})();
