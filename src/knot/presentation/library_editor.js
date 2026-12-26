/* Only included when the owner starts a local editing session. */
const LibraryEditor = (() => {
  /** @param {unknown} cause @returns {EditorError} */
  function failure(cause) {
    return cause instanceof Error ? cause : new Error('The request failed.', { cause });
  }

  /** @param {Pick<LibrarySnapshot['authoring'], 'base' | 'token'>} config */
  function client(config) {
    /**
     * @template ResponseBody
     * @param {string} route
     * @param {NoteSubmission | PrioritySubmission | ReviewSubmission | {body:string;format:string} | {query:string;expected:string}} [payload]
     * @returns {Promise<ResponseBody>}
     */
    async function request(route, payload) {
      let response;
      try {
        response = await fetch(config.base + route, {
          method: payload === undefined ? 'GET' : 'POST',
          headers: {
            'X-Knot-Session': config.token,
            ...(payload === undefined ? {} : { 'Content-Type': 'application/json' }),
          },
          ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
          cache: 'no-store',
          credentials: 'omit',
        });
      } catch (cause) {
        throw new Error(
          'Cannot reach the local session. Your draft is still here; retry when connected.',
          { cause },
        );
      }
      const result = await response.json();
      if (!response.ok)
        throw Object.assign(new Error(result.error || 'The request failed.'), {
          status: response.status,
          current: result.current,
        });
      return result;
    }

    return {
      /** @param {string} id @returns {Promise<EditorNote>} */
      read: (id) => request('note?' + new URLSearchParams({ note: id })),
      /** @returns {Promise<LibrarySnapshot>} */
      snapshot: () => request('snapshot'),
      /** @param {{query:string;expected:string}} payload @returns {Promise<SelectResult>} */
      query: (payload) => request('query', payload),
      /** @param {ReviewSubmission} payload @returns {Promise<ReviewReceipt>} */
      review: (payload) => request('review', payload),
      /** @returns {Promise<{themes: LibraryTheme[]}>} */
      themes: () => request('themes'),
      /** @param {PrioritySubmission} payload @returns {Promise<{saved:PriorityChoice|boolean}>} */
      priority: (payload) => request('graph-priority', payload),
      /** @param {{body:string;format:string}} payload @returns {Promise<{html:string}>} */
      preview: (payload) => request('preview', payload),
      /** @param {NoteSubmission} payload @returns {Promise<EditorReceipt>} */
      write: (payload) => request('expected' in payload ? 'save' : 'create', payload),
    };
  }

  /** @param {string} original @param {string} entered */
  function body(original, entered) {
    // Textareas normalise CRLF. Preserve unchanged bytes and an existing CRLF convention.
    if (entered === original.replace(/\r\n?/g, '\n')) return original;
    return original.includes('\r\n') && !/(^|[^\r])\n/.test(original)
      ? entered.replace(/\n/g, '\r\n')
      : entered;
  }

  /**
   * @param {EditorDraft} draft
   * @param {EditorFields} fields
   * @returns {NoteSubmission}
   */
  function submission(draft, fields) {
    return {
      note: draft.note,
      title: fields.title || null,
      body: body(draft.body, fields.body),
      navigation: fields.navigation,
      ...(draft.creating
        ? { author: fields.author || null, format: fields.format }
        : { expected: draft.revision }),
    };
  }

  /** @param {LibraryTheme[]} saved @param {LibraryTheme[] | null} catalogue */
  function themeChoices(saved, catalogue) {
    // Saved labels are evidence of the selection at that revision, not catalogue edits.
    const choices = [...saved];
    for (const theme of catalogue || [])
      if (!choices.some((t) => t.id === theme.id))
        choices.push({ id: theme.id, label: theme.label });
    return choices;
  }

  return { client, body, submission, themeChoices, failure };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = LibraryEditor;
