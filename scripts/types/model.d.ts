// The legacy and Library graphs share filter semantics, but retain their own
// display records and the original order of the exported objects.
type Facets = { kind?: string; themeIds?: string[] };
type FilterNode = Facets & {
  id: string;
  label?: string;
  aliases?: string[];
  role?: string;
  entityTypes?: string[];
  themeId?: string;
};
type FilterAttribute = Facets & { id: string; from: string; status?: string; origin?: string };
type FilterEdge = FilterAttribute & {
  label?: string;
  to: string;
  organisation?: boolean;
  navigation?: boolean;
  memberships?: Record<string, unknown>;
};
type GraphFilters = {
  themes: Set<string>;
  types: Set<string>;
  statuses: Set<string>;
  origins: Set<string>;
  hiddenEntities: Set<string>;
  kind: string;
  focus: string | null;
  focusHops: number;
  showThemes: boolean;
  showNotes: boolean;
};
type LibraryFilters = {
  status?: string;
  origin?: string;
  theme?: string;
  type?: string;
  kind?: string;
  showNotes?: boolean;
};
type LibraryRecord = ((LibraryNote & { role: 'note' }) | (LibraryEntity & { role: 'entity' })) & {
  label: string;
  entityTypes: string[];
};
type LibraryNode = LibraryRecord & { themeIds: string[] };
type LibraryEdge = Omit<LibraryRelation, 'kind'> & {
  navigation: boolean;
  kind: string;
  themeIds: string[];
};
type RecordMap = Map<string, LibraryRecord>;
type Folder = { key: string; title: string; count: number; groups: Map<string, LibraryNote[]> };
type Collection = { type: string; id?: string; entityType?: string; showAll?: boolean };
type SearchOptions = { role?: string; kind?: string; collection?: Collection };
type GraphLimits = { nodes: number; edges: number; branch?: number };
type Exploration = {
  seed: string | null;
  filters?: LibraryFilters;
  full?: boolean;
  expanded?: string[];
  collapsed?: string[];
  preferred?: string[];
  hops?: number;
  inspected?: string;
};
type Neighbourhood = {
  nodes: LibraryRecord[];
  edges: LibraryEdge[];
  omitted: number;
  hiddenEdges: number;
  tree: Set<string>;
  depth: Map<string, number>;
};
type LibraryRoute = {
  view: string;
  question?: QuestionSpec;
  review?: ReviewRoute;
  id?: string | null;
  revision?: string | null;
  pin?: string;
  folder?: string;
  group?: string;
  map?: string;
};
type LibraryIndex = ReturnType<typeof LibraryModel.create>;
