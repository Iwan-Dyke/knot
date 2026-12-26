/* Optional local editor. Only the serving process supplies a session capability. */
const LibraryAuthoring = (() => {
  /** @param {LibraryIndex} index @param {EditorActions} actions */
  function create(index, { selection, refresh }) {
    const $ = LibraryDOM.byId,
      api = LibraryEditor.client(index.model.authoring),
      dialog = $('note-editor'),
      organisation = LibraryOrganisation.create(index, api.themes);
    /** @type {EditorDraft | null} */
    let draft = null;
    /** @type {EditorReceipt | null} */
    let committed = null;
    let baseline = '',
      busy = false,
      uncertain = false,
      previewSequence = 0;

    const values = () =>
      JSON.stringify([
        $('editor-title').value,
        $('editor-body').value,
        $('editor-author').value,
        $('editor-format').value,
        organisation.value(),
      ]);
    const dirty = () => dialog.open && values() !== baseline;
    /** @param {boolean} value */
    function lock(value) {
      busy = value;
      organisation.lock(value);
      for (const id of /** @type {const} */ ([
        'editor-save',
        'editor-cancel',
        'editor-reload',
        'editor-preview-toggle',
        'editor-title',
        'editor-body',
        'editor-author',
        'editor-format',
      ]))
        $(id).disabled = value;
    }
    /** @param {EditorNote} note */
    function populate(note, creating = false) {
      lock(false);
      draft = { ...note, creating };
      committed = null;
      uncertain = false;
      previewSequence++;
      $('editor-title').value = note.title || '';
      $('editor-body').value = note.body;
      $('editor-author').value = note.author || '';
      $('editor-format').value = note.format;
      $('editor-new-fields').hidden = !creating;
      $('editor-heading').textContent = creating ? 'New note' : 'Edit note';
      $('editor-attribution').textContent = creating
        ? 'Write freely. A title and author are optional.'
        : `Author: ${note.author || 'Unknown'} · ${note.format === 'org' ? 'Org' : 'Markdown'} · Earlier revisions are preserved.`;
      $('editor-status').textContent = '';
      $('editor-conflict').hidden = true;
      $('editor-preview').hidden = true;
      $('editor-preview-toggle').setAttribute('aria-expanded', 'false');
      $('editor-save').textContent = 'Save note';
      organisation.reset(note);
      baseline = values();
      if (!dialog.open) dialog.showModal();
      $('editor-title').focus();
    }
    function payload() {
      return LibraryEditor.submission(draft, {
        title: $('editor-title').value,
        body: $('editor-body').value,
        navigation: organisation.value(),
        author: $('editor-author').value,
        format: $('editor-format').value,
      });
    }
    async function openExisting() {
      if (dialog.open) return;
      const id = selection().id;
      $('authoring-status').textContent = 'Opening current version…';
      try {
        const note = await api.read(id);
        if (dialog.open || selection().id !== id) return;
        populate(note);
        $('authoring-status').textContent = '';
      } catch (cause) {
        $('authoring-status').textContent = LibraryEditor.failure(cause).message;
      }
    }
    /** @param {string | null} [note] */
    async function refreshed(note = null) {
      const snapshot = await api.snapshot();
      refresh(snapshot, note);
    }
    /** @param {EditorError} error */
    function reportFailure(error) {
      if (committed) {
        $('editor-status').textContent =
          'Your note is saved. Library could not refresh. Retry refresh to display it.';
        $('editor-save').textContent = 'Retry refresh';
        return;
      }
      if (error.status && error.status < 500) uncertain = false;
      $('editor-status').textContent = error.message;
      if (error.current) {
        $('editor-current-title').textContent = error.current.title || 'Untitled note';
        $('editor-current-body').textContent = error.current.body;
        organisation.comparison(error.current.navigation);
        $('editor-conflict').hidden = false;
      }
    }

    async function save() {
      if (busy) return;
      if (!committed && !organisation.valid()) return;
      previewSequence++;
      lock(true);
      $('editor-status').textContent = committed ? 'Refreshing Library…' : 'Saving…';
      try {
        if (!committed) {
          const changes = payload();
          uncertain = true;
          committed = await api.write(changes);
          uncertain = false;
        }
        await refreshed(committed.note);
        dialog.close();
        $('authoring-status').textContent = 'Saved.';
      } catch (cause) {
        reportFailure(LibraryEditor.failure(cause));
      } finally {
        lock(false);
        if (committed && dialog.open) {
          organisation.lock(true);
          for (const id of /** @type {const} */ ([
            'editor-title',
            'editor-body',
            'editor-author',
            'editor-format',
          ]))
            $(id).disabled = true;
        }
      }
    }
    function cancel() {
      if (busy) return;
      const question = uncertain
        ? 'The last save could not be confirmed. Close the editor and check the Library before creating another note?'
        : !committed && dirty()
          ? 'Discard this unsaved draft?'
          : null;
      if (question && !confirm(question)) return;
      uncertain = false;
      previewSequence++;
      dialog.close();
    }
    async function preview() {
      const sequence = ++previewSequence;
      $('editor-status').textContent = 'Preparing preview…';
      try {
        const result = await api.preview({
          body: LibraryEditor.body(draft.body, $('editor-body').value),
          format: draft.creating ? $('editor-format').value : draft.format,
        });
        if (sequence !== previewSequence || !dialog.open) return;
        $('editor-preview').innerHTML = result.html;
        $('editor-preview').hidden = false;
        $('editor-preview-toggle').setAttribute('aria-expanded', 'true');
        $('editor-status').textContent = 'Preview of your current writing.';
      } catch (cause) {
        if (sequence === previewSequence && dialog.open)
          $('editor-status').textContent = LibraryEditor.failure(cause).message;
      }
    }
    function update() {
      const route = selection(),
        note = index.model.notes[route.id];
      $('authoring-controls').hidden = route.view === 'idle';
      $('edit-note').hidden =
        route.view !== 'library' || Boolean(route.revision) || !note || Boolean(note.method);
    }
    $('authoring-controls').hidden = false;
    $('interface-mode').textContent = index.model.authoring.review
      ? 'LOCAL LIBRARY · EDITING & REVIEW ENABLED'
      : 'LOCAL LIBRARY · NOTE EDITING ENABLED';
    $('session-kind').textContent = index.model.authoring.demo ? 'Temporary demo' : 'Local session';
    $('snapshot-help').textContent = index.model.authoring.demo
      ? 'These example notes and your changes disappear when you stop the demo. Your selected dataset stays untouched.'
      : 'Saves refresh this Library. Use Refresh for changes made elsewhere. Keep the local session URL private.';
    $('new-note').addEventListener('click', () => {
      lock(false);
      populate(
        {
          note: 'urn:knot:note:' + crypto.randomUUID(),
          title: null,
          body: '',
          author: null,
          format: 'markdown',
        },
        true,
      );
    });
    $('edit-note').addEventListener('click', openExisting);
    $('editor-save').addEventListener('click', save);
    $('editor-preview-toggle').addEventListener('click', preview);
    $('editor-cancel').addEventListener('click', cancel);
    dialog.addEventListener('cancel', (event) => {
      event.preventDefault();
      cancel();
    });
    $('editor-reload').addEventListener('click', async () => {
      if (busy || !confirm('Discard your draft and load the latest saved version?')) return;
      lock(true);
      try {
        populate(await api.read(draft.note));
      } catch (cause) {
        $('editor-status').textContent = LibraryEditor.failure(cause).message;
      } finally {
        lock(false);
      }
    });
    for (const id of /** @type {const} */ (['editor-body', 'editor-format']))
      $(id).addEventListener('input', () => {
        previewSequence++;
        $('editor-preview').hidden = true;
        $('editor-preview-toggle').setAttribute('aria-expanded', 'false');
      });
    $('refresh-library').addEventListener('click', async () => {
      $('refresh-library').disabled = true;
      $('authoring-status').textContent = 'Refreshing…';
      try {
        await refreshed();
        $('authoring-status').textContent = 'Library refreshed.';
      } catch (cause) {
        $('authoring-status').textContent = LibraryEditor.failure(cause).message;
      } finally {
        $('refresh-library').disabled = false;
      }
    });
    window.addEventListener('beforeunload', (event) => {
      if (busy || uncertain || (!committed && dirty())) {
        event.preventDefault();
        event.returnValue = '';
      }
    });
    return { update };
  }
  return { create };
})();
