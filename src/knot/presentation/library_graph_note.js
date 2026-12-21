/* Keep the selected note independent of hover, label changes and live frames. */
const LibraryGraphNote = (() => {
  const { byId: $, button, element, link } = LibraryDOM;

  /** @param {LibraryRecord} record @param {number} total @param {NamedMap} [tree] */
  function description(record, total, tree) {
    const type = tree?.qualifiers.get(record.id) || LibraryMapLabels.category(record);
    const hint = tree?.priorities.get(record.id);
    return [
      type,
      hint && LibraryMapPriorities.describe(hint),
      total + (total === 1 ? ' connection' : ' connections'),
    ]
      .filter(Boolean)
      .join(' · ');
  }

  /** @param {LibraryIndex} index @param {LibraryRecord} record @param {LibraryEdge[]} edges */
  function visibleNotes(index, record, edges) {
    if (!record) return [];
    const id = record.id;
    if (record.role === 'note') return [id];
    // Only explicit associations still present under the display filters qualify.
    const visible = new Set(edges.filter((e) => e.navigation && e.to === id).map((e) => e.from));
    return (index.associated.get(id) || []).filter((note) => visible.has(note));
  }

  // Short windows can put the whole note below the fold. Reveal its opening on
  // an explicit selection only, never on hover, camera changes or history replay.
  function reveal() {
    const content = $('graph-note').querySelector('.note-body, .muted');
    if (!content?.getClientRects().length) return;
    const panel = $('main-panel');
    const { top, bottom } = content.getBoundingClientRect();
    const line = parseFloat(getComputedStyle(content).lineHeight);
    const remaining = panel.getBoundingClientRect().bottom - top;
    if (remaining < Math.min(bottom - top, 1.5 * line))
      panel.scrollTop += Math.min(bottom - top, 3 * line) - remaining;
  }

  /**
   * @param {HTMLElement} content
   * @param {LibrarySnapshot} model
   * @param {LibraryNote} note
   * @param {Navigate} navigate
   */
  function renderText(content, model, note, navigate) {
    content.replaceChildren();
    if (note.qualification) content.append(element('p', note.qualification, 'qualification'));
    const body = model.bodies[note.body];
    if (!body?.text)
      content.append(element('p', body ? 'Empty note.' : 'Note text unavailable.', 'muted'));
    else {
      const { article, draw } = LibraryReader.createBody(body, note, navigate, 'graph-');
      draw();
      content.append(article);
    }
  }

  /**
   * @param {HTMLElement} panel
   * @param {number} total
   * @param {(offset:number)=>void} step
   */
  function noteReference(panel, total, step) {
    const reference = element('div', undefined, 'graph-note-reference');
    const title = element('span');
    title.setAttribute('aria-live', 'polite');
    reference.append(title);
    if (total > 1) {
      const previous = button('←', () => step(-1));
      const next = button('→', () => step(1));
      previous.setAttribute('aria-label', 'Previous associated note');
      next.setAttribute('aria-label', 'Next associated note');
      reference.append(previous, next);
    }
    panel.append(reference);
    return title;
  }

  /**
   * @param {LibraryIndex} index
   * @param {string} id
   * @param {GraphState} state
   * @param {boolean} onMap
   * @param {Navigate} navigate
   * @param {GraphActions['changed']} changed
   */
  function render(index, id, state, onMap, navigate, changed) {
    const preview = $('map-preview');
    const record = index.byId.get(id);
    const edges = index.eligible(state.filters).adjacent.get(id) || [];
    const notes = visibleNotes(index, record, edges);
    const panel = $('graph-note');
    panel.replaceChildren();
    $('map-peek').replaceChildren();
    const parent = onMap ? $('map-sheet') : $('graph-panel');
    if (preview.parentElement !== parent) parent.append(preview);
    preview.hidden = !onMap && !notes.length;
    panel.hidden = $('graph-record').hidden = !notes.length;
    if (!notes.length) {
      state.previewNote = null;
      $('graph-record-title').textContent = $('graph-record-meta').textContent = '';
      return;
    }

    const entity = record.role === 'entity';
    $('graph-record-title').textContent = record.title;
    $('graph-record-meta').textContent = description(record, edges.length);
    // Prefer the note just followed if this entity is explicitly associated with it.
    let position = Math.max(0, notes.indexOf(state.previewNote));
    const title = entity ? noteReference(panel, notes.length, step) : null;
    // Only replace the text so the paging buttons retain keyboard focus.
    const content = element('div');
    panel.append(content);
    function show() {
      const note = index.model.notes[notes[position]];
      state.previewNote = note.id;
      panel.setAttribute('aria-label', (entity ? 'Associated note · ' : 'Note · ') + note.title);
      if (title) {
        const count = notes.length > 1 ? ' ' + (position + 1) + ' of ' + notes.length : '';
        title.replaceChildren('Associated note' + count + ' · ', link(note, 'library', navigate));
      }
      renderText(content, index.model, note, navigate);
    }
    /** @param {number} offset */
    function step(offset) {
      position = (position + offset + notes.length) % notes.length;
      show();
      reveal();
      changed();
    }
    show();
  }
  return { description, render, reveal };
})();
