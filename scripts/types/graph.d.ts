type Point = { x: number; y: number };
type GraphPositions = Record<string, Point>;
type GraphScene = { nodes: LibraryRecord[]; edges: LibraryEdge[] };
type VisibleGraph = GraphScene & Partial<Neighbourhood>;
type BranchCamera = { position: Point; scale: number };
type BranchLayout = {
  seed: string;
  spacing: number;
  positions: GraphPositions;
  camera?: BranchCamera;
  fitScale?: number;
};
type GraphLayouts = { focused?: BranchLayout; map?: MapPose; live?: MapPose };
type GraphState = Required<Exploration> & {
  branches: boolean;
  cross: boolean;
  extra: number;
  live: boolean;
  focusedLive: boolean;
  spacing: number;
  positions?: GraphPositions;
  layouts?: GraphLayouts;
  camera?: BranchCamera;
  fitScale?: number;
  mapOpen?: MapPose;
  mapFocus?: MapSelection;
  previewNote?: string | null;
  inspectionOrigin?: { scroll: number; list: boolean };
};
type GraphActions = {
  navigate: Navigate;
  changed: (filtersChanged?: boolean) => void;
  selected: () => string | null;
  route: () => LibraryRoute;
  citation: Citation;
  placeContext: () => void;
};
type LibraryGraphController = ReturnType<typeof LibraryGraph.create>;
type BranchAction = 'include' | 'expand' | 'collapse';
type ConnectionActions = Pick<GraphActions, 'navigate' | 'citation'> & {
  inspect: (edge: string | null) => void;
  focus: (id: string) => void;
  branch: (parent: string, target: string, action: BranchAction) => void;
};
type ConnectionList = {
  id: string;
  state: GraphState;
  visible: VisibleGraph;
  follow: Navigate;
  onMap: boolean;
  emptyMessage: (id: string) => string;
};
type MapCamera = Point & { radius: number };
type LivePositions = {
  positions: Float32Array;
  spacing: number;
  settled: boolean;
  scope: string;
  openingStep: number;
};
type MapPose = {
  layout?: LabelLayout;
  beforeFocus?: { camera: MapCamera; layout?: LabelLayout };
  id?: string;
  via?: string;
  camera?: MapCamera;
  bundles?: string[];
  live?: LivePositions;
};
type BranchOptions = {
  physics: {
    enabled: boolean;
    stabilization: { enabled: boolean; fit: boolean };
    solver: string;
    barnesHut: { springLength: number; gravitationalConstant: number; avoidOverlap: number };
  };
};
type BranchNetwork = Pick<VisNetwork, 'startSimulation' | 'stopSimulation'> & {
  setOptions(options: BranchOptions): void;
};
