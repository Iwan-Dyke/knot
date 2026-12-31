/* A bounded queue and one evidence reader. The optional writer is never bundled offline. */
const LibraryReviewQueue = (() => {
  const { byId: $, element, button, paged, routeLink } = LibraryDOM;
  const { queues, filtered, initial, outcome } = LibraryReviewModel;
  const pageSize = 40;
  /**
   * @param {LibraryIndex} index @param {ReturnType<typeof LibraryReader.create>} reader
   * @param {Navigate} navigate @param {()=>void} save @param {ReviewRefresh} refresh
   */
  function create(index, reader, navigate, save, refresh) {
    const panel = $('review-panel'),
      nav = $('review-nav'),
      search = $('review-search'),
      list = $('review-list'),
      title = $('review-title'),
      details = $('review-details'),
      actions = $('review-actions'),
      notice = $('review-notice');
    const compact = matchMedia('(max-width: 820px)');
    /** @type {LibraryRoute} */
    let selection;
    /** @type {ReturnType<typeof queues>} */
    let data;
    /** @type {LibrarySnapshot['claims']} */
    let source;
    /** @type {ReviewItem[]} */
    let items = [];
    /** @type {ReviewItem | undefined} */
    let active;
    /** @type {ReviewState} */
    let restored;
    /** @type {ReviewState['groups']} */
    let groups;
    /** @type {ReviewReceipt} */
    let receipt;
    let queue = '',
      page = 0;
    /** @param {string} queue @param {string} [target] @returns {LibraryRoute} */
    function route(queue, target) {
      return {
        view: 'review',
        id: selection.id,
        revision: selection.revision,
        review: { queue, target },
      };
    }
    const showDetails = LibraryReviewDetails.create(index, reader, navigate, route);
    const editor = index.model.authoring ? LibraryReviewEditor.create(index, complete) : null;

    /** @type {ReviewComplete} */
    function complete(snapshot, item, result) {
      const matches = filtered(items, search.value);
      const position = matches.findIndex((entry) => entry.id === item.id);
      receipt = result;
      let target = item.id;
      if (result?.action === 'correct') {
        target = result.replacement_id || result.proposal;
        search.value = '';
      } else if (result) {
        target = (matches[position + 1] || matches[position - 1])?.id;
        if (!target) search.value = '';
      }
      refresh(snapshot, route(item.queue, target));
    }

    /** @param {boolean} open */
    function browse(open) {
      document.body.classList.toggle('review-listing', open);
      $('review-browse').setAttribute('aria-expanded', String(open));
    }
    $('review-browse').addEventListener('click', () => {
      browse(true);
      (search.hidden ? $('review-claims') : search).focus();
    });
    function closeList() {
      browse(false);
      $('review-browse').focus({ preventScroll: true });
    }
    $('review-close-list').addEventListener('click', closeList);
    nav.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && compact.matches && !search.value) closeList();
    });
    compact.addEventListener('change', () => {
      // On entry the user may already have opened the list in the new layout.
      if (!compact.matches) browse(false);
    });
    for (const kind of ['claims', 'identities', 'history']) {
      $('review-' + kind).addEventListener('click', () => navigate(route(kind)));
    }
    /** @param {ReviewItem} item */
    function row(item) {
      const entry = button('', () => navigate(route(item.queue, item.id)));
      entry.className = 'review-row';
      entry.dataset.target = item.id;
      entry.setAttribute('aria-current', String(active?.id === item.id));
      entry.append(element('strong', item.title), element('span', item.detail));
      return entry;
    }

    /** @param {ReviewItem[]} matches */
    function steps(matches) {
      const controls = $('review-steps');
      controls.replaceChildren();
      const position = matches.findIndex((item) => item.id === active?.id);
      if (position < 0) return;
      const counter = element('span', position + 1 + ' of ' + matches.length);
      controls.append(counter);
      if (matches.length < 2) return;
      for (const [label, offset] of /** @type {const} */ ([
        ['Previous', -1],
        ['Next', 1],
      ])) {
        const item = matches[position + offset];
        const step = button(offset === 1 ? '→' : '←', () => navigate(route(item.queue, item.id)));
        step.disabled = !item;
        step.setAttribute('aria-label', label + ' review item');
        step.title = label + ' review item';
        controls.append(step);
      }
    }

    function drawList() {
      list.replaceChildren();
      search.hidden = !items.length;
      const matches = filtered(items, search.value);
      const count = $('review-count');
      const label =
        queue === 'history'
          ? 'decisions'
          : queue === 'identities'
            ? 'entity matches'
            : 'relationships';
      count.textContent = search.value
        ? matches.length + ' of ' + items.length + ' ' + label
        : queue === 'history'
          ? 'Recent decisions'
          : 'Awaiting review';
      paged(list, matches, row, {
        size: pageSize,
        initialPage: page,
        empty: search.value
          ? 'No matches. Try a name or identifier.'
          : queue === 'history'
            ? 'No decisions yet.'
            : 'Nothing pending.',
        onPage: (value) => {
          page = value;
          list.querySelector('button')?.focus();
          save();
        },
      });
      steps(matches);
    }
    search.addEventListener('input', () => {
      page = 0;
      drawList();
      save();
    });
    nav.addEventListener(
      'scroll',
      () => {
        if (!panel.hidden) save();
      },
      { passive: true },
    );

    function empty() {
      const target = selection.review?.target;
      const prior = target && data.history.find((item) => item.event.target === target);
      if (target) {
        title.textContent = prior ? 'Already reviewed' : 'Review item unavailable';
        details.append(
          element('p', 'This item is no longer pending or is not included in this snapshot.'),
        );
        if (prior) details.append(routeLink('See decision', route('history', prior.id), navigate));
        else details.append(routeLink('Browse pending relationships', route('claims'), navigate));
      } else if (queue === 'history') {
        title.textContent = 'No decisions yet';
        details.append(
          element(
            'p',
            'Relationship decisions and entity matches reviewed here will appear in History.',
          ),
        );
      } else if (queue === 'identities') {
        title.textContent = 'No pending entity matches';
        details.append(
          element(
            'p',
            'This queue compares an imported name with a proposed entity. Shared names alone don’t create a match.',
          ),
        );
        if (data.claims.length) {
          groups = showDetails.groups(data.claims, restored);
        }
      } else {
        title.textContent = 'No pending relationships';
        details.append(
          element(
            'p',
            'Only unreviewed claims with source evidence appear here. Note links and theme memberships stay separate.',
          ),
        );
        if (data.identities.length)
          details.append(routeLink('Review entity matches', route('identities'), navigate));
      }
    }

    /** @param {PendingReview} item */
    function decisions(item) {
      if (item.queue === 'identities' && !item.match.claims.length) {
        actions.append(
          element('p', 'This match needs a source passage before it can be reviewed.'),
        );
        return;
      }
      if (!editor) {
        const note = element('p', undefined, 'review-readonly');
        note.append(
          'This is an offline copy. Open the original dataset with ',
          element('code', 'knot serve'),
          ' to save decisions.',
        );
        actions.append(note);
        return;
      }
      const buttons = element('div', undefined, 'button-row');
      for (const [label, action] of /** @type {const} */ ([
        ['Approve', 'accept'],
        ['Correct', 'correct'],
        ['Reject', 'reject'],
      ])) {
        const control = button(label, () => editor.open(item, action));
        control.dataset.action = action;
        control.setAttribute('aria-haspopup', 'dialog');
        buttons.append(control);
      }
      actions.append(
        buttons,
        element(
          'p',
          item.queue === 'identities'
            ? 'An identity decision leaves relationship reviews unchanged.'
            : 'Approval covers this interpretation of the source. Entity matches are reviewed separately.',
          'metadata',
        ),
      );
    }

    /** @param {LibraryRoute} current */
    function render(current) {
      if (!data || source !== index.model.claims) {
        source = index.model.claims;
        data = queues(index);
      }
      selection = current;
      const kind = current.review?.queue || 'claims';
      if (restored) search.value = restored.query;
      else if (queue !== kind || !current.review?.target) search.value = '';
      queue = kind;
      items =
        queue === 'claims'
          ? data.claims
          : queue === 'identities'
            ? data.identities
            : queue === 'history'
              ? data.history
              : [];
      active =
        (restored?.selected && items.find((item) => item.id === restored.selected)) ||
        initial(items, current, index.model);
      for (const [name, entries] of Object.entries(data)) {
        const tab = $('review-' + name);
        tab.setAttribute('aria-pressed', String(queue === name));
        if (name !== 'history') tab.querySelector('span').textContent = String(entries.length);
      }
      browse(false);
      title.replaceChildren();
      details.replaceChildren();
      actions.replaceChildren();
      notice.replaceChildren();
      groups = undefined;
      if (receipt) {
        notice.append(
          receipt.action === 'correct'
            ? 'Correction saved. The replacement still needs review. '
            : outcome(receipt.action) + '. ',
          routeLink('View decision', route('history', receipt.id), navigate),
        );
        if (receipt.organisation === 'stale') {
          notice.append(
            element(
              'p',
              'Decision saved. Themes and types could not refresh. Check the organisation files and run just organise.',
            ),
          );
        }
        receipt = null;
      }
      $('review-kind').textContent =
        queue === 'history'
          ? 'Decision history'
          : queue === 'identities'
            ? 'Unreviewed entity match'
            : 'Unreviewed relationship';
      if (active) {
        showDetails.render(active);
        if (active.queue !== 'history') decisions(active);
      } else empty();
      const matches = filtered(items, search.value);
      // A list search never changes the decision in the reader by itself.
      if (!restored && active && !matches.includes(active)) search.value = '';
      page =
        restored?.page ??
        Math.max(0, Math.floor(filtered(items, search.value).indexOf(active) / pageSize));
      drawList();
      if (restored) {
        nav.scrollTop = restored.scroll;
        details.querySelectorAll('details').forEach((d, i) => {
          d.open = !!restored.open[i];
        });
      } else {
        const selected = list.querySelector('[aria-current="true"]');
        if (selected && !compact.matches) {
          const bounds = selected.getBoundingClientRect();
          if (
            bounds.bottom > nav.getBoundingClientRect().bottom ||
            bounds.top < nav.getBoundingClientRect().top
          )
            nav.scrollTop += bounds.top - nav.getBoundingClientRect().top - nav.clientHeight / 3;
        } else nav.scrollTop = 0;
      }
      restored = null;
    }
    return {
      render,
      dismiss: () => {
        browse(false);
        editor?.dismiss();
      },
      capture: () => ({
        query: search.value,
        selected: active?.id,
        page,
        groups,
        scroll: nav.scrollTop,
        open: [...details.querySelectorAll('details')].map((d) => d.open),
      }),
      /** @param {ReviewState} state */
      restore(state) {
        restored = state;
      },
    };
  }
  return { create };
})();
