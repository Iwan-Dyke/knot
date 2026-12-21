// The layout worker sees only display identities and numeric endpoints.
type LayoutNode = Pick<LibraryRecord, 'id' | 'title' | 'role'>;
type LayoutLink = Pick<LibraryEdge, 'from' | 'to' | 'navigation'>;
type LayoutInput = { nodes: LayoutNode[]; endpoints: Uint32Array };
type MapRegion = {
  key: string;
  title: string;
  parent: string | null;
  ids: string[];
  children: MapRegion[];
  x?: number;
  y?: number;
  radius?: number;
};
type SpatialGrid = { side: number; cells: Map<number, number[]> };
type Density = { width: number; height: number; pixels: Uint8ClampedArray };
type WorkerLayout = {
  regions: Map<string, MapRegion>;
  positions: Map<string, Point>;
  grids: SpatialGrid[];
  edgeCount: number;
  density: Density | null;
};
type MapTree = WorkerLayout & { byId: RecordMap };
type MapRecordName = Pick<
  LibraryRecord,
  'id' | 'title' | 'role' | 'entityTypes' | 'kind' | 'aliases'
>;
type PriorityReason = 'hub' | 'bridge' | 'hub-bridge';
type MapPriority = { level: Exclude<PriorityLevel, 'normal'>; reason: 'saved' | PriorityReason };
type NamedMap = MapTree & {
  qualifiers: Map<string, string>;
  priorities: Map<string, MapPriority>;
};
type EligibleGraph = ReturnType<LibraryIndex['eligible']>;
type MapMotion = [enabled: boolean, spacing: number, selected: string | null];
type MapItem = { record?: string; edge?: string };
type MapActions = {
  navigate: Navigate;
  relationship: (edge: LibraryEdge, expanded?: boolean) => HTMLElement;
  inspect: (id: string | null) => void;
  moved: () => void;
  onFrame: (nodes: LibraryRecord[], edges: LibraryEdge[]) => void;
  fit: () => void;
};

type MapMark = Point & { id: string; rank: number; index: number; weight: number; note: boolean };
type MapPoints = Map<string, MapMark>;
// A null radius highlights direct neighbours with the map still visible.
type MapSelection = { id: string; extra: string[]; hops: number | null };
type MapNeighbourhood = ReturnType<typeof LibraryMapFocus.trace>;
type DragPin = Point & { index: number };
type SimulationGeometry = {
  seeds: Float32Array;
  aspect: number;
  openingStep: number;
};
type SimulationInput = SimulationGeometry & { positions: Float32Array; links: Uint32Array };
type SimulationStep = {
  spacing: number;
  pin?: DragPin | null;
  steps: number;
  output: Float32Array<ArrayBuffer>;
};
type SimulationFrame = Pick<SimulationStep, 'output'> & { moving: boolean };
type Simulation = (request: SimulationStep) => SimulationFrame;

type VisitMark = (point: MapMark) => boolean | void;
type MapFrame = ReturnType<typeof LibraryMapLayout.view>;
type LabelSize = { w: number; h: number };
type LabelBox = { left: number; right: number; top: number; bottom: number };
type MapAim = Point & { id?: string };
type LabelSlot = { id: string; anchor: number; promoted?: boolean };
type LabelLayout = { width: number; height: number; level: number; slots: LabelSlot[] };
type MapLabel = LabelSlot & Point & { box: LabelBox; left: number; top: number; opacity?: number };
type LabelCandidate = Point & { id: string; priority: number; old?: LabelSlot & { order: number } };
type LabelOptions = {
  selected: string;
  neighbourhood?: MapNeighbourhood;
  priorities?: Map<string, MapPriority>;
  neighbours: Map<string, number>;
  measure: (ids: string[]) => Map<string, LabelSize>;
  aim?: MapAim;
  hovered?: string;
  connections?: Map<string, LibraryEdge[]>;
};
type MapCurve = { start: Point; control: Point; tip: Point; path: Path2D };
type MapLine = MapCurve & {
  edge: LibraryEdge;
  parallel: boolean;
  primary: boolean;
  label: LabelBox | false | null;
};
type MapColors = Record<'node' | 'note' | 'edge' | 'navigation' | 'accent', string>;

type MapSegment = { a: MapMark; b: MapMark; edge: LibraryEdge };
type MapDrawing = MapFrame & {
  neighbourhood?: MapNeighbourhood;
  contextInk: number;
  nearbySize: number;
  size: number;
  ink: number;
  ratio: number;
  focus: number;
  focusInk: number;
  indices: number[];
};
type MapGL = WebGLRenderingContext | WebGL2RenderingContext;
type MapUniforms = Record<string, WebGLUniformLocation>;
type MapBase = ReturnType<typeof LibraryMapBase.create>;
type LiveNetwork = ReturnType<typeof LibraryLive.create>;

type SceneOptions = Pick<MapActions, 'navigate' | 'inspect' | 'moved' | 'onFrame' | 'fit'> & {
  base: MapBase;
  live: LiveNetwork | null;
  tree: NamedMap;
  filtered: EligibleGraph;
  region: MapRegion;
  selection: MapSelection | null;
  selected: string;
  preview: (item: MapItem | null) => void;
  start: MapCamera | null;
  saved: MapPose | null;
  inspected: string | null;
};
