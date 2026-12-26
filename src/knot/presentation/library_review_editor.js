/* Included only in a loopback session started with --allow-review. */
const LibraryReviewEditor = (() => {
  const { element, byId: $, button } = LibraryDOM;
  const labels = {
    accept: ['Approve', 'Confirm approval'],
    correct: ['Correct', 'Save correction'],
    reject: ['Reject', 'Confirm rejection'],
  };

  /** @param {PendingReview} item @param {ReviewAction} action */
  function consequence(item, action) {
    if (item.queue === 'identities') {
      if (action === 'correct')
        return 'Propose a different entity for this mention. The new match still needs review.';
      if (action === 'reject')
        return 'Keep these identities separate. The source and its relationships stay in place.';
      return 'Resolve this name in this source to the proposed entity across the graph. Relationship decisions stay unchanged.';
    }
    if (action === 'correct')
      return 'Keep the original and its evidence in History. The replacement will be inferred and unreviewed.';
    if (action === 'reject')
      return 'Remove this claim from active results and the graph. Its original evidence stays in History.';
    return 'Approve how this claim represents its source. This does not verify the event itself or decide any identity match.';
  }

  /** @param {LibraryIndex} index @param {PendingReview} item @param {HTMLElement} fields */
  function correction(index, item, fields) {
    /** @type {ReviewChange} */
    const changed = {};
    const qualifiers = LibraryMapLabels.qualifiers(index.byId);
    const identifiers = LibraryDOM.details('Record identifiers');
    /** @param {'subject'|'object'|'entity'} key @param {string} label @param {string} original @param {string} currentName */
    function endpoint(key, label, original, currentName) {
      const name = (/** @type {string} */ id) => {
        const title = id === original ? currentName : index.byId.get(id)?.title;
        const detail = qualifiers.get(id);
        return detail ? title + ' · ' + detail : title || id;
      };
      const choose = button('', () => {
        const choices = index.records
          .filter(
            (record) =>
              item.queue === 'claims' ||
              (record.role === 'entity' && record.id !== item.match.source),
          )
          .map((record) => ({
            key: record.id,
            name: name(record.id),
            count: 0,
            hints: [record.title, ...(record.aliases || [])],
          }));
        LibraryQuestionPicker.chooseTerm(
          label,
          choices,
          changed[key] || original,
          (id) => {
            if (id === original) delete changed[key];
            else changed[key] = id;
            display(id);
            fields.dispatchEvent(new Event('input', { bubbles: true }));
            choose.focus();
          },
          { required: true, heading: 'Choose ' + label.toLowerCase() },
        );
      });
      const field = element('div', undefined, 'review-endpoint');
      const identifier = element('p');
      identifiers.append(identifier);
      choose.dataset.field = key;
      choose.setAttribute('aria-haspopup', 'dialog');
      field.append(element('span', label), choose);
      /** @param {string} id */
      function display(id) {
        choose.replaceChildren(element('strong', name(id)));
        choose.title = id;
        identifier.textContent = label + ' · ' + id;
        choose.setAttribute('aria-label', label + ' · ' + name(id) + '. Choose another record');
        choose.classList.toggle('changed', id !== original);
      }
      display(original);
      fields.append(field);
    }

    /** @param {'value'|'rationale'} key @param {string} label @param {string} original */
    function text(key, label, original) {
      const title = element('label', label);
      const area = element('textarea');
      area.rows = 2;
      area.required = true;
      area.name = key;
      area.value = original;
      area.addEventListener('input', () => {
        if (area.value === original) delete changed[key];
        else changed[key] = area.value;
      });
      title.append(area);
      fields.append(title);
    }
    if (item.queue === 'identities') {
      const { entity } = item.match;
      endpoint('entity', 'Matching entity', entity, index.byId.get(entity)?.title || entity);
    } else {
      const { subject, object, predicate, rationale } = item.claim;
      endpoint('subject', 'Subject', subject.id, subject.label);
      const relation = element('label', 'Relationship');
      const select = element('select');
      select.name = 'predicate';
      for (const iri of index.model.authoring.review.predicates) {
        const title = LibraryQuestionModel.verb(iri) + ' · ' + iri.split(/[:/#]/).at(-1);
        select.add(new Option(title, iri));
      }
      select.value = predicate;
      select.required = true;
      select.addEventListener('change', () => {
        if (select.value === predicate) delete changed.predicate;
        else changed.predicate = select.value;
      });
      relation.append(select);
      fields.append(relation);
      if (object.literal)
        text(
          'value',
          'Value · ' + (object.language || object.datatype.split('#').at(-1)),
          object.value,
        );
      else endpoint('object', 'Object', object.id, object.label);
      text('rationale', 'Claim rationale', rationale);
    }
    fields.append(identifiers);
    return changed;
  }

  /** @param {LibraryIndex} index @param {ReviewComplete} complete */
  function create(index, complete) {
    const dialog = $('review-dialog');
    const api = LibraryEditor.client(index.model.authoring);
    let reviewer = '',
      busy = false;
    dialog.addEventListener('cancel', (event) => {
      if (busy) event.preventDefault();
    });

    /** @param {PendingReview} item @param {ReviewAction} action */
    function open(item, action) {
      if (busy) return;
      const expected = index.model.manifest.fingerprint;
      const [word, confirm] = labels[action];
      const heading = element(
        'h2',
        word +
          (item.queue === 'claims' ? ' relationship' : ' entity match') +
          (action === 'correct' ? '' : '?'),
      );
      heading.id = 'review-prompt';
      const summary = element('p', undefined, 'review-original');
      summary.append(element('strong', item.title + ' '), item.detail);
      const impact = element('p', consequence(item, action), 'review-impact');
      const form = element('form');
      const controls = element('fieldset');
      const fields = element('div', undefined, 'review-changes');
      const change = action === 'correct' ? correction(index, item, fields) : undefined;
      const who = element('label', 'Reviewer');
      const name = element('input');
      name.type = 'text';
      name.name = 'reviewer';
      name.autocomplete = 'off';
      name.required = true;
      name.maxLength = 200;
      name.value = reviewer;
      name.placeholder = 'Your name';
      who.append(name);
      const why = element('label', 'Reason for this decision');
      const reason = element('textarea');
      reason.name = 'reason';
      reason.rows = 2;
      reason.required = true;
      reason.maxLength = 4000;
      reason.placeholder = 'What does the evidence support?';
      why.append(reason);
      const status = element('p');
      status.setAttribute('role', 'status');
      const cancel = button('Cancel', () => dialog.close());
      const submit = element('button', confirm, 'review-primary');
      submit.type = 'submit';
      const buttons = element('div', undefined, 'button-row');
      buttons.append(cancel, submit);
      controls.append(fields, who, why);
      form.append(controls, status, buttons);
      dialog.replaceChildren(heading, summary, impact, form);

      /** @type {ReviewReceipt | undefined} */
      let receipt;
      let refreshOnly = false;
      form.addEventListener('input', () => {
        if (!busy && !refreshOnly) status.textContent = '';
      });
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (busy) return;
        if (!refreshOnly) {
          if (change && !Object.keys(change).length) {
            status.textContent =
              item.queue === 'claims'
                ? 'Change a record, relationship, value or rationale first.'
                : 'Choose a different entity first.';
            return;
          }
          if (!name.value.trim() || !reason.value.trim()) {
            status.textContent = 'Enter your name and a reason for this decision.';
            return;
          }
        }
        busy = true;
        controls.disabled = submit.disabled = cancel.disabled = true;
        status.textContent = refreshOnly ? 'Refreshing the queue…' : 'Saving decision…';
        try {
          /** @type {LibrarySnapshot | undefined} */
          let snapshot;
          if (!refreshOnly) {
            /** @type {ReviewSubmission} */
            const decision = {
              kind: item.queue === 'claims' ? 'claim' : 'identity',
              action,
              target: item.id,
              reviewer: name.value.trim(),
              reason: reason.value.trim(),
              expected,
              ...(change ? { change } : {}),
            };
            receipt = await api.review(decision);
            reviewer = name.value.trim();
            refreshOnly = true;
            snapshot = LibraryReviewModel.afterApproval(index.model, decision, receipt);
            if (!snapshot) status.textContent = 'Decision saved. Refreshing the queue…';
          }
          if (!snapshot && dialog.open) snapshot = await api.snapshot();
          // History navigation can dismiss the dialog mid-request. A refresh would
          // reset the new investigation or interrupt Idle. Leave the choice to the owner.
          if (!dialog.open) {
            $('authoring-status').textContent = receipt
              ? receipt.organisation === 'stale'
                ? 'Decision saved. Check the organisation files and run just organise.'
                : 'Decision saved. Use Refresh to see the changes.'
              : 'Use Refresh to check the latest decisions.';
            return;
          }
          dialog.close();
          complete(snapshot, item, receipt);
        } catch (cause) {
          const error = LibraryEditor.failure(cause);
          // A lost response may mask a successful write. Retry only the read.
          if (refreshOnly || error.status === 409 || !error.status || error.status >= 500) {
            refreshOnly = true;
            status.textContent = receipt
              ? 'Decision saved. Refresh to see the updated queue.'
              : error.status === 409
                ? 'The dataset changed. Refresh and inspect the evidence again before deciding.'
                : 'Could not confirm the decision. Refresh and check History before trying again.';
            submit.textContent = 'Refresh queue';
            cancel.textContent = 'Close';
          } else status.textContent = error.message;
          if (!dialog.open) $('authoring-status').textContent = status.textContent;
        } finally {
          busy = false;
          controls.disabled = false;
          if (refreshOnly) {
            // Keep the draft selectable for copying while preventing a second write.
            for (const field of controls.querySelectorAll('input,textarea'))
              if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)
                field.readOnly = true;
            for (const choice of controls.querySelectorAll('select,button'))
              if (choice instanceof HTMLSelectElement || choice instanceof HTMLButtonElement)
                choice.disabled = true;
          }
          submit.disabled = cancel.disabled = false;
        }
      });
      dialog.showModal();
      if (action === 'correct') fields.querySelector('button')?.focus();
      else (reviewer ? reason : name).focus();
      dialog.scrollTop = 0;
    }
    return {
      open,
      dismiss() {
        if ($('question-picker').open) $('question-picker').close();
        if (dialog.open) dialog.close();
      },
    };
  }
  return { create };
})();
