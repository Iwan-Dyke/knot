// Only the surfaces of the bundled vis-network API used in these viewers.
type VisClick = { nodes: string[]; edges: string[]; pointer: { DOM: Point } };
type VisItem = { id: string; label?: string; width?: number; hidden?: boolean };
interface VisData<T extends VisItem> {
  length: number;
  get(): T[];
  get(id: string): T;
  getIds(): string[];
  update(items: Partial<T> | Partial<T>[]): void;
  remove(ids: string[]): void;
  clear(): void;
}
interface VisNetwork {
  body: {
    nodes: GraphPositions;
    data: { edges: VisData<VisItem>; nodes: VisData<VisItem & { opacity: number }> };
  };
  physics: { options: { enabled: boolean } };
  getPosition(id: string): Point;
  getPositions(ids?: string[]): GraphPositions;
  getScale(): number;
  getViewPosition(): Point;
  moveNode(id: string, x: number, y: number): void;
  moveTo(options: Partial<BranchCamera> & { animation?: boolean }): void;
  canvasToDOM(point: Point): Point;
  setOptions(options: object): void;
  fit(options?: object): void;
  focus(id: string, options: object): void;
  on(event: 'afterDrawing', listener: (ctx: CanvasRenderingContext2D) => void): void;
  on(event: 'click' | 'doubleClick', listener: (params: VisClick) => void): void;
  on(event: string, listener: () => void): void;
  emit(event: string, params: Pick<VisClick, 'nodes' | 'edges'>): void;
  startSimulation(): void;
  stopSimulation(): void;
  selectNodes(ids: string[], highlightEdges?: boolean): void;
  selectEdges(ids: string[]): void;
  unselectAll(): void;
  redraw(): void;
}
declare const vis: {
  DataSet: new () => VisData<VisItem>;
  Network: new (
    parent: HTMLElement,
    data: { nodes: VisData<VisItem>; edges: VisData<VisItem> },
    options: object,
  ) => VisNetwork;
};
