// Controls with more specific APIs than HTMLElement in the two HTML templates.
type ViewerControls = Record<
  | 'animate-layout'
  | 'cross-links'
  | 'edge-labels'
  | 'cluster-guides'
  | 'editor-author'
  | 'editor-link-search'
  | 'editor-title'
  | 'entity-search'
  | 'knowledge-search'
  | 'review-search'
  | 'node-spacing'
  | 'note-links'
  | 'theme-links',
  HTMLInputElement
> &
  Record<
    | 'claim-kind'
    | 'claim-origin'
    | 'claim-status'
    | 'claim-theme'
    | 'editor-format'
    | 'graph-type'
    | 'index-order'
    | 'kind-filter'
    | 'note-kind'
    | 'record-filter',
    HTMLSelectElement
  > &
  Record<
    'connections-panel' | 'editor-organisation' | 'live-tools' | 'recent-group' | 'search-options',
    HTMLDetailsElement
  > &
  Record<
    | 'clear-filters'
    | 'clear-focus'
    | 'collapse-folders'
    | 'contract-focus'
    | 'editor-cancel'
    | 'editor-preview-toggle'
    | 'editor-reload'
    | 'editor-save'
    | 'editor-theme-retry'
    | 'expand-focus'
    | 'fit-graph'
    | 'focused-graph'
    | 'graph-fit'
    | 'graph-reset'
    | 'hop-less'
    | 'hop-more'
    | 'layout-graph'
    | 'layout-toggle'
    | 'pause-layout'
    | 'refresh-library'
    | 'reset-hops'
    | 'show-neighbours',
    HTMLButtonElement
  > & {
    'question-choice': HTMLSelectElement;
    'question-file': HTMLInputElement;
    'question-query': HTMLDialogElement;
    'question-picker': HTMLDialogElement;
    'review-dialog': HTMLDialogElement;
    'query-text': HTMLTextAreaElement;
    'query-run': HTMLButtonElement;
    'editor-organisation-fields': HTMLFieldSetElement;
    'note-editor': HTMLDialogElement;
    'editor-body': HTMLTextAreaElement;
  };
type ViewerElement<K extends string> = K extends keyof ViewerControls
  ? ViewerControls[K]
  : HTMLElement;
type ReadingOptions = { size?: string; raw?: boolean; open?: boolean[]; pin?: string };
type Navigate = (route: LibraryRoute, options?: NavigateOptions) => void;
type SelectCollection = (
  type: string,
  id: string | null,
  title: string,
  options?: { role?: string; entityType?: string },
) => void;
type RecordLink = (id: string, view?: string) => HTMLAnchorElement;
type Citation = (
  pin: EvidencePin,
  options?: { expanded?: boolean; inline?: boolean },
) => HTMLElement;
