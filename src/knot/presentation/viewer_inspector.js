/* Selection details for the PyVis export. Only active claims supply evidence. */
const ViewerInspector = (() => {
  const { byId: $, element, button: action } = ViewerDOM;
  /**
   * @param {HTMLElement} parent
   * @param {string} title
   * @param {string} text
   */
  const field = (parent, title, text) => {
    parent.append(element('h4', title), element('div', text ?? 'Not recorded', 'evidence-text'));
  };

  /** @param {InspectorOptions} options */
  function create({
    byNode,
    byEdge,
    sourceEdges,
    inspectNode,
    inspectEdge,
    focus,
    membershipText,
  }) {
    /** @type {ViewerNotes} */
    const noteData = JSON.parse(
      document.getElementById('curated-notes')?.textContent || '{"notes":{},"entities":{}}',
    );
    /**
     * @param {string} id
     * @param {number} index
     * @param {OpenNotes} previous
     */
    function noteCard(id, index, previous) {
      const note = noteData.notes[id];
      const card = element('details', undefined, 'curated-note');
      card.dataset.note = id;
      card.open = previous.has(id) ? previous.get(id).open : index === 0;
      card.append(element('summary', note.title));
      card.append(
        element(
          'p',
          `${note.method ? 'Curated by' : 'Author:'} ${note.author || 'Unknown'}${note.kind ? ' · ' + note.kind : ''}`,
          'hint',
        ),
      );
      card.append(element('div', note.body, 'note-body'));
      const sources = element('details', undefined, 'note-sources');
      sources.open = previous.get(id)?.sourcesOpen || false;
      sources.append(element('summary', 'Sources & qualifications'));
      if (note.method) {
        field(sources, 'Scope', note.qualification);
        field(
          sources,
          'Curation',
          note.method === 'faithful_restatement' ? 'Faithful restatement' : 'Synthesis',
        );
      }
      for (const source of note.sources) {
        field(sources, 'Source', source.title + (source.author ? ' · ' + source.author : ''));
        field(sources, 'Original quotation', source.quote);
        field(sources, 'Location', `${source.text_path} · line ${source.start_line}`);
        field(sources, 'Source revision', source.revision);
      }
      field(sources, 'Note identifier', note.id);
      field(sources, 'Note revision', note.revision);
      card.append(sources);
      return card;
    }

    /**
     * @param {HTMLElement} panel
     * @param {string} entity
     * @param {OpenNotes} previous
     */
    function renderNotes(panel, entity, previous) {
      const ids = [
        ...new Set([
          ...(noteData.notes[entity] ? [entity] : []),
          ...(noteData.entities[entity] || []),
        ]),
      ];
      const section = element('section', undefined, 'curated-notes');
      const readingNote = !!noteData.notes[entity];
      section.append(element('h4', readingNote ? 'Note text' : `Associated notes (${ids.length})`));
      if (!ids.length) {
        section.append(element('p', 'No note is associated with this subject yet.', 'hint'));
      } else {
        section.append(
          element(
            'p',
            readingNote
              ? 'Saved writing. Select a claim connection to see the evidence cited for that claim.'
              : 'Reading associated with this subject. This list is independent of claim filters; these notes do not necessarily support the visible claims.',
            'hint',
          ),
        );
      }

      ids.forEach((id, index) => section.append(noteCard(id, index, previous)));
      panel.append(section);
    }
    /**
     * @param {HTMLElement} panel
     * @param {ViewerNode} node
     * @param {ViewerGraph} visible
     */
    function renderAttributes(panel, node, visible) {
      const attributes = visible.attributes.filter((a) => a.from === node.id);
      if (attributes.length) panel.append(element('h4', `${attributes.length} visible attributes`));
      for (const attribute of attributes) {
        const words = attribute.label.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
        const name = words.charAt(0).toUpperCase() + words.slice(1);
        const value = attribute.detail.literal_value;
        const text = name + (value.length <= 100 ? ': ' + value : ' (text value)');
        const button = action(text, () => inspectEdge(attribute.id));
        button.className = 'attribute';
        button.append(
          element('small', `${attribute.status} · ${attribute.origin} · ${attribute.kind}`),
        );
        panel.append(button);
      }
    }

    /**
     * @param {HTMLElement} panel
     * @param {ViewerNode} node
     * @param {ViewerGraph} visible
     */
    function renderConnections(panel, node, visible) {
      const connected = [...visible.claims, ...visible.navigation].filter(
        (e) => e.from === node.id || e.to === node.id,
      );
      panel.append(element('h4', `${connected.length} visible connections`));
      if (!connected.length) {
        const hasConnections = sourceEdges.some(
          (e) => !e.organisation && (e.from === node.id || e.to === node.id),
        );
        panel.append(
          element(
            'p',
            hasConnections
              ? 'Current filters hide these connections. Reset filters to widen the view.'
              : 'No saved connections yet.',
            'hint',
          ),
        );
      }
      for (const edge of connected) {
        const text = `${byNode.get(edge.from).label} → ${edge.label} → ${byNode.get(edge.to).label}`;
        const button = action(text, () => inspectEdge(edge.id));
        button.className = 'connection';
        button.append(
          element(
            'small',
            edge.navigation
              ? 'Note link · navigation'
              : `Claim · ${edge.status} · ${edge.origin} · ${edge.kind}`,
          ),
        );
        panel.append(button);
      }
    }

    /**
     * @param {HTMLElement} panel
     * @param {ViewerNode} node
     * @param {ViewerGraph} visible
     * @param {OpenNotes} previous
     */
    function renderRecord(panel, node, visible, previous) {
      panel.append(element('h3', node.label));
      if (node.role === 'theme') {
        field(panel, 'Identifier', node.id);
        panel.append(
          element(
            'p',
            'An overlapping navigation category. Membership review does not accept its claims.',
          ),
        );
        return;
      }
      panel.append(element('p', (node.entityTypes || ['Entity']).join(' · '), 'hint'));
      if (!visible.nodes.some((n) => n.id === node.id)) {
        panel.append(
          element(
            'p',
            'Outside the current graph filters. You can still read this record here.',
            'hint',
          ),
        );
      }
      panel.append(
        action(node.role === 'note' ? 'Focus on this note' : 'Focus on this entity', () => {
          focus(node.id);
        }),
      );
      renderNotes(panel, node.id, previous);
      renderAttributes(panel, node, visible);
      renderConnections(panel, node, visible);
      const identifiers = element('details');
      identifiers.append(
        element('summary', node.role === 'note' ? 'Note details' : 'Entity details'),
      );
      field(identifiers, 'Identifier', node.id);
      if (node.aliases?.length)
        field(identifiers, 'Historical names and aliases', node.aliases.join('\n'));
      panel.append(identifiers);
    }

    /** @param {HTMLElement} panel @param {ViewerEdge | ViewerAttribute} edge */
    function renderClaim(panel, edge) {
      const { detail } = edge;
      panel.append(
        element(
          'h3',
          edge.attribute
            ? `${detail.subject} · ${detail.relation}`
            : `${detail.subject} → ${detail.relationship_label || detail.relation} → ${detail.object}`,
        ),
      );
      if (edge.attribute) {
        field(panel, 'Value (literal)', detail.literal_value);
        field(panel, 'Datatype', detail.object_datatype);
        if (detail.object_language) field(panel, 'Language', detail.object_language);
      }
      field(panel, 'Claim', `${edge.status} · ${edge.origin} · ${edge.kind}`);
      if (detail.relationship_label) field(panel, 'RDF predicate', detail.relation);
      field(panel, 'Rationale', detail.rationale);
      for (const account of detail.evidence_accounts || []) {
        field(
          panel,
          account.relationship === 'RepeatedAccount'
            ? 'Repeated source account'
            : 'Unresolved source overlap',
          account.qualification,
        );
        field(panel, 'Account qualification by', account.reviewer);
      }
      if (detail.themes) field(panel, 'Themes (separate review)', detail.themes);
      panel.append(element('h4', 'Evidence cited by this claim'));
      for (const evidence of detail.evidence) {
        field(panel, 'Source snapshot', evidence.snapshot);
        field(panel, 'Exact quotation', evidence.quote);
      }
      field(panel, 'Assertion identifier', edge.id);
      if (detail.kind_type_review) {
        const extra = element('details');
        extra.append(element('summary', 'Classification details'));
        field(extra, 'Classification review', detail.kind_type_review);
        panel.append(extra);
      }
    }

    /** @param {HTMLElement} panel @param {ViewerEdge | ViewerAttribute} edge */
    function renderRelation(panel, edge) {
      if (edge.organisation) {
        panel.append(element('h3', 'Theme membership'));
        field(panel, 'Theme', byNode.get(edge.from).label);
        field(panel, 'Entity', byNode.get(edge.to).label);
        field(panel, 'Visible supporting memberships', membershipText(edge));
        panel.append(
          element('p', 'Navigation only. Membership review is independent of claim review.'),
        );
        return;
      }
      const detail = edge.detail;
      if (edge.navigation) {
        panel.append(
          element(
            'h3',
            `${byNode.get(edge.from).label} → ${edge.label} → ${byNode.get(edge.to).label}`,
          ),
        );
        field(panel, 'Connection explanation', detail.rationale);
        panel.append(
          element(
            'p',
            'A saved note connection. It does not imply agreement, causation or claim acceptance.',
            'hint',
          ),
        );
        panel.append(action('Read source note', () => inspectNode(detail.note, true)));
        panel.append(action('Explore linked subject', () => inspectNode(edge.to, true)));
        field(panel, 'Saved in note revision', detail.revision);
        return;
      }
      renderClaim(panel, edge);
    }

    /** @param {ViewerSelection | null} selection @param {ViewerGraph} visible */
    function renderSelection(selection, visible) {
      const panel = $('selection-detail');
      /** @type {OpenNotes} */
      const previous = new Map();
      if (selection?.node && panel.dataset.entity === selection.node) {
        panel.querySelectorAll('details.curated-note').forEach((item) => {
          const card = /** @type {HTMLDetailsElement} */ (item);
          previous.set(card.dataset.note, {
            open: card.open,
            sourcesOpen: card.querySelector('details').open,
          });
        });
      }
      panel.dataset.entity = selection?.node || '';
      panel.replaceChildren();
      if (!selection) {
        panel.append(element('p', 'Nothing selected.', 'hint'));
        return;
      }

      if (selection.node) renderRecord(panel, byNode.get(selection.node), visible, previous);
      else renderRelation(panel, byEdge.get(selection.edge));
    }
    return renderSelection;
  }
  return { create };
})();
