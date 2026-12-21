// The earlier PyVis export supplies three globals before the viewer starts.
declare var nodes: VisData<ViewerNode>;
declare var edges: VisData<ViewerEdge>;
declare var network: VisNetwork;
declare var knotViewer: { inspectNode(id: string, pan?: boolean): void };
type ViewerFacet = 'themes' | 'types' | 'statuses' | 'origins';
type ViewerRow = { row: HTMLElement; check: HTMLInputElement; description: HTMLElement };
type ViewerSelection = { node?: string; edge?: string };
type ViewerRelatedNote = {
  id: string;
  title: string;
  body: string;
  revision: string;
  author?: string;
  kind?: string;
  method?: string;
  qualification?: string;
  sources: {
    title: string;
    author?: string;
    quote: string;
    text_path: string;
    start_line: number;
    revision: string;
  }[];
};
type ViewerNotes = { notes: Record<string, ViewerRelatedNote>; entities: Record<string, string[]> };
type OpenNotes = Map<string, { open: boolean; sourcesOpen: boolean }>;
type ViewerDetail = {
  note?: string;
  revision?: string;
  rationale: string;
  subject: string;
  relation: string;
  relationship_label?: string;
  object: string;
  literal_value?: string;
  object_datatype?: string;
  object_language?: string;
  evidence_accounts?: { relationship: string; qualification: string; reviewer: string }[];
  themes?: string;
  evidence: { snapshot: string; quote: string }[];
  kind_type_review?: string;
};
type ViewerItem = VisItem & { themeDetails?: LibraryTheme[]; physics?: boolean };
type ViewerAttribute = FilterAttribute &
  ViewerItem & {
    detail: ViewerDetail;
    attribute?: boolean;
    organisation?: false;
    navigation?: false;
    to?: never;
  };
type ViewerNode = FilterNode &
  ViewerItem & {
    attributes?: ViewerAttribute[];
    color: { background: string };
  };
type ViewerEdge = FilterEdge &
  ViewerItem & {
    detail?: ViewerDetail;
    attribute?: false;
    dashes?: boolean | number[];
    title?: string;
    color?: string;
    memberships?: Record<string, string>;
  };
type ViewerGraph = ReturnType<typeof filterGraph<ViewerNode, ViewerEdge, ViewerAttribute>>;
type InspectorOptions = {
  byNode: Map<string, ViewerNode>;
  byEdge: Map<string, ViewerEdge | ViewerAttribute>;
  sourceEdges: ViewerEdge[];
  inspectNode: (id: string, pan?: boolean) => void;
  inspectEdge: (id: string) => void;
  focus: (id: string) => void;
  membershipText: (edge: ViewerEdge) => string;
};
