/* Reading, provenance and context renderers consume the shared snapshot only. */
const LibraryReader = (() => {
  const { element, button, details, section, field, badge, local, date, link, paged } = LibraryDOM;

  /** @param {string} text @param {EvidencePin} [pin] */
  function exactSource(text, pin) {
    const pre = element('pre', undefined, 'source-text');
    // Evidence locators count Unicode characters. DOM text offsets count UTF-16 units.
    const offset = Number(pin?.locator?.characterOffset ?? pin?.character_offset);
    if (pin && Number.isSafeInteger(offset) && offset >= 0) {
      let start = 0;
      for (let i = 0; i < offset && start < text.length; i++)
        start += text.codePointAt(start) > 0xffff ? 2 : 1;
      if (text.startsWith(pin.quote, start)) {
        pre.append(
          text.slice(0, start),
          element('mark', pin.quote, 'cited-passage'),
          text.slice(start + pin.quote.length),
        );
        return pre;
      }
    }
    pre.textContent = text;
    return pre;
  }

  /**
   * Both views use the same allowlisted snapshot markup and literal source fallback.
   * @param {LibrarySnapshot['bodies'][string]} body
   * @param {LibrarySource | LibraryNote} source
   * @param {Navigate} navigate
   * @param {string} [prefix]
   * @param {EvidencePin} [pin]
   */
  function createBody(body, source, navigate, prefix = '', pin) {
    const article = element('div', undefined, 'note-body');
    const draw = (raw = false) => {
      article.dataset.raw = String(raw);
      article.replaceChildren();
      if (raw || !body.html?.[source.format]) article.append(exactSource(body.text, pin));
      else {
        article.innerHTML = body.html[source.format];
        // The hidden Library and the graph can hold the same formatted note.
        if (prefix)
          for (const target of article.querySelectorAll('[id]')) target.id = prefix + target.id;
        // Keep the original heading and anchor, but display a matching title just once.
        const heading = article.firstElementChild;
        if (
          heading?.matches('h1') &&
          heading.textContent.trim() === source.title &&
          !heading.querySelector('a, code, img')
        )
          heading.classList.add('repeated-title');
      }
    };
    article.addEventListener('click', (event) => {
      const a = /** @type {Element} */ (event.target).closest('a');
      if (!a) return;
      if (a.dataset.record) {
        event.preventDefault();
        navigate({ view: 'library', id: a.dataset.record });
      }
      if (a.dataset.anchor) {
        event.preventDefault();
        document.getElementById(prefix + a.dataset.anchor)?.scrollIntoView();
      }
    });
    return { article, draw };
  }

  /**
   * @param {LibraryIndex} index
   * @param {Navigate} navigate
   * @param {SelectCollection} onCollection
   */
  function create(index, navigate, onCollection) {
    const model = index.model;
    /** @type {RecordLink} */
    const recordLink = (id, view = 'library') =>
      link(index.byId.get(id) || { id, title: 'Not included: ' + id }, view, navigate);

    const { citation, claimCard, answerEvidence } = LibraryEvidence.create(
      model,
      navigate,
      recordLink,
    );
    /** @param {HTMLElement} parent @param {string} id */
    function appendNavigation(parent, id) {
      /** @type {[string,LibraryRelation[],(edge:LibraryRelation)=>string][]} */
      const groups = [
        [
          'Outgoing note links',
          (index.outgoing.get(id) || []).filter((e) => e.kind === 'link'),
          (e) => e.to,
        ],
        [
          'Backlinks',
          (index.incoming.get(id) || []).filter((e) => e.kind === 'link'),
          (e) => e.from,
        ],
        [
          'Related entities',
          (index.outgoing.get(id) || []).filter((e) => e.kind === 'association'),
          (e) => e.to,
        ],
        [
          'Associated notes',
          (index.incoming.get(id) || []).filter((e) => e.kind === 'association'),
          (e) => e.from,
        ],
      ];
      for (const [title, items, target] of groups)
        if (items.length) {
          const group = section(parent, title);
          paged(group, items, (e) => {
            const row = element('div', undefined, 'history-row');
            const other = recordLink(target(e));
            if (e.label === 'links to' || e.label === 'about') row.append(other);
            else if (id === e.from)
              row.append(element('strong', 'This note ' + e.label + ' '), other);
            else
              row.append(
                other,
                element(
                  'strong',
                  ' ' + e.label + (model.notes[id] ? ' this note' : ' this subject'),
                ),
              );
            row.append(element('p', e.reason, 'metadata'));
            return row;
          });
        }
    }

    /** @param {HTMLElement} parent @param {LibraryRecord} record */
    function appendLocations(parent, record) {
      const memberships = record.navigation?.themes || record.themes || [];
      if (memberships.length) {
        const group = section(parent, 'Other locations');
        for (const theme of memberships) {
          group.append(
            button(theme.label, () => onCollection('theme', theme.id, theme.label)),
            element('p', theme.status || 'Author declared navigation', 'metadata'),
          );
        }
      }
      if (record.role === 'note' && record.sources?.length) {
        const group = section(parent, 'Sources of this curated note');
        record.sources.forEach((p) => group.append(citation(p)));
      }
    }

    /**
     * @param {HTMLElement} parent
     * @param {string} id
     * @param {LibraryFilters} filters
     */
    function appendClaims(parent, id, filters) {
      const all = index.claimIndex.get(id) || [],
        claims = all.filter(
          (c) =>
            (!filters.status || filters.status === 'all' || c.status === filters.status) &&
            (!filters.origin || filters.origin === 'all' || c.origin === filters.origin) &&
            (!filters.theme || c.themes.some((t) => t.id === filters.theme)) &&
            (!filters.kind || c.kind === filters.kind),
        );
      const group = section(parent, 'Source-backed relationships');
      if (all.length !== claims.length)
        group.append(
          element(
            'p',
            `${all.length - claims.length} relationships hidden by review/origin filters.`,
            'metadata',
          ),
        );
      paged(group, claims, claimCard);
      const inactive = Object.values(model.historical_claims).filter(
        (c) =>
          !model.claims[c.id] &&
          ((c.display_subject || c.subject) === id || (c.display_object || c.object) === id),
      );
      if (inactive.length) {
        const history = section(parent, 'Historical relationships');
        for (const c of inactive) {
          const card = details(`${c.subject_label} → ${local(c.predicate)} → ${c.object_label}`);
          card.append(badge(local(c.status)), badge(local(c.lifecycle)), element('p', c.rationale));
          c.evidence.forEach((p) => card.append(citation(p)));
          history.append(card);
        }
      }
    }

    /**
     * @param {HTMLElement} parent
     * @param {string} id
     * @param {LibraryFilters} [filters]
     * @param {string | null} [revision]
     */
    function renderContext(parent, id, filters = {}, revision = null) {
      parent.replaceChildren();
      const record = index.byId.get(id);
      if (!record) {
        parent.append(element('p', 'Select a note or entity to inspect its context.', 'muted'));
        return;
      }
      if (revision && record.revision !== revision)
        parent.append(
          element(
            'p',
            'Connections below describe the current snapshot. The reader shows the explicitly selected historical revision.',
            'notice',
          ),
        );
      const identity = details('Record details');
      parent.append(identity);
      field(identity, 'Canonical ID', id);
      if (record.role === 'entity') {
        field(identity, 'Types', record.entityTypes.join(', '));
        for (const typing of record.typing || [])
          field(
            identity,
            'Typing qualification',
            `${typing.origin || 'Unknown'} · ${typing.status} ${typing.rationale || ''}`,
          );
        if (record.aliases?.length) field(identity, 'Aliases', record.aliases.join(' · '));
      }

      appendNavigation(parent, id);
      appendLocations(parent, record);
      appendClaims(parent, id, filters);
    }
    /**
     * @param {HTMLElement} parent
     * @param {LibrarySource | LibraryNote} source
     * @param {ReadingOptions} settings
     * @param {EvidencePin} [pin]
     */
    function content(parent, source, settings, pin) {
      const body = model.bodies[source.body];
      if (!body) {
        parent.append(
          element('p', 'This historical body is not included in this snapshot.', 'notice'),
        );
        return;
      }
      const toolbar = element('div', undefined, 'button-row');
      const { article, draw } = createBody(body, source, navigate, '', pin);
      article.classList.add('reader-content');
      toolbar.append(
        button('Formatted', () => draw()),
        button('Exact source', () => draw(true)),
      );
      const smaller = button('A−', () => {
        article.style.fontSize =
          Math.max(0.85, (parseFloat(article.style.fontSize) || 1.18) - 0.1) + 'rem';
      });
      const larger = button('A+', () => {
        article.style.fontSize =
          Math.min(2, (parseFloat(article.style.fontSize) || 1.18) + 0.1) + 'rem';
      });
      smaller.setAttribute('aria-label', 'Decrease reading text size');
      larger.setAttribute('aria-label', 'Increase reading text size');
      toolbar.append(smaller, larger);
      const options = details('Reading options');
      options.append(toolbar);
      parent.append(options, article);
      if (settings.size) article.style.fontSize = settings.size;
      draw(settings.raw ?? !!pin);
    }
    /**
     * @param {HTMLElement} parent
     * @param {string} id
     * @param {LibraryRecord} record
     * @param {string} revision
     * @param {ReadingOptions} settings
     */
    function renderRevision(parent, id, record, revision, settings) {
      const source = model.sources[revision];
      const valid =
        record?.role === 'note'
          ? record.history.some((r) => r.revision === revision)
          : id === revision;
      if (!valid) {
        parent.append(element('p', 'This revision is not part of the selected record.', 'notice'));
        return;
      }
      if (!source) {
        parent.append(
          element(
            'p',
            'Revision metadata is available, but this historical body is not included. It remains preserved in the dataset.',
            'notice',
          ),
          element('pre', `knot show ${id} --revision ${revision}`),
        );
        return;
      }
      const pin = details('Pinned source revision · hashes and ID');
      field(pin, 'Revision', revision);
      field(pin, 'Snapshot SHA-256', source.sha256);
      field(pin, 'Text SHA-256', source.text_sha256);
      field(parent, 'Author', source.author);
      parent.append(pin);
      if (record?.role === 'note' && record.revision !== revision)
        parent.append(button('Read current note', () => navigate({ view: 'library', id })));
      let cited;
      if (settings.pin) {
        for (const claim of [
          ...Object.values(model.claims),
          ...Object.values(model.historical_claims),
        ]) {
          cited = claim.evidence.find((p) => p.id === settings.pin && p.revision === revision);
          if (cited) break;
        }
      }
      content(parent, source, settings, cited);
      for (const pin of source.derivation?.sources || []) parent.append(citation(pin));
    }

    /** @param {HTMLElement} parent @param {LibraryNote} record */
    function renderTimeline(parent, record) {
      const id = record.id;
      const timeline = details(`Revision history (${record.history.length})`);
      field(timeline, 'Current revision as of export', record.revision);
      paged(timeline, [...record.history].reverse(), (r) => {
        const row = element('div', undefined, 'history-row');
        field(row, 'When', date(r.modified_at));
        field(row, 'Author', r.author);
        field(row, 'Saved by', r.agent);
        field(row, 'Reason', r.reason);
        field(row, 'Revision', r.revision);
        field(row, 'Body SHA-256', r.body_sha256);
        if (model.sources[r.revision])
          row.append(
            button(
              r.revision === record.revision ? 'Read current revision' : 'Read this revision',
              () => navigate({ view: 'library', id, revision: r.revision }),
            ),
          );
        else
          row.append(
            element('p', 'Body not included in this snapshot; preserved in the dataset.', 'muted'),
          );
        return row;
      });
      parent.append(timeline);
    }

    /**
     * @param {HTMLElement} parent
     * @param {LibraryNote} record
     * @param {ReadingOptions} settings
     */
    function renderNote(parent, record, settings) {
      const byline = element('div', undefined, 'byline');
      byline.append(badge(record.kind || 'Unspecified kind'), badge(record.format));
      field(byline, record.method ? 'Curated author' : 'Author', record.author);
      field(byline, 'Modified', date(record.modified_at));
      parent.append(byline);
      if (record.qualification) parent.append(element('p', record.qualification, 'qualification'));
      content(parent, record, settings);
      if (record.sources.length) {
        const group = section(parent, 'Evidence and original authors');
        record.sources.forEach((p) => group.append(citation(p)));
      }
      renderTimeline(parent, record);
    }

    /**
     * @param {HTMLElement} parent
     * @param {LibraryEntity & {entityTypes:string[]}} record
     */
    function renderEntity(parent, record) {
      const id = record.id;
      const aliases = record.aliases.filter((alias) => alias !== record.title);
      if (aliases.length) field(parent, 'Also known as', aliases.join(' · '));
      const group = section(parent, 'Associated notes');
      group.classList.add('associated-index');
      paged(group, index.associated.get(id) || [], (note) => {
        const row = element('div', undefined, 'history-row');
        const source = index.byId.get(note);
        if (source?.role === 'note') {
          const entry = LibraryDirectory.leaf(source, {
            view: 'library',
            folder: 'subjects',
            group: id,
          });
          row.append(LibraryFolders.row(index, entry, navigate));
        } else row.append(recordLink(note));
        return row;
      });
      const attributes = (index.claimIndex.get(id) || []).filter((c) => c.object.literal);
      if (attributes.length) {
        const values = section(parent, 'Attributes');
        attributes.forEach((c) => values.append(claimCard(c)));
      }
    }

    /**
     * @param {HTMLElement} parent
     * @param {string} id
     * @param {string | null} revision
     * @param {ReadingOptions} [settings]
     */
    function render(parent, id, revision, settings = {}) {
      if (!revision && model.sources[id] && !index.byId.has(id)) revision = id;
      parent.replaceChildren();

      const record = index.byId.get(id);
      if (revision) return renderRevision(parent, id, record, revision, settings);
      if (!record) {
        parent.append(
          element(
            'p',
            'Not included in this snapshot. No record was substituted by name.',
            'notice',
          ),
        );
        return;
      }

      if (record.role === 'note') renderNote(parent, record, settings);
      else renderEntity(parent, record);
    }
    return { render, renderContext, citation, claimCard, answerEvidence };
  }
  return { create, createBody };
})();
