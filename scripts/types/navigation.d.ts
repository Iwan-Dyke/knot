type SearchState = {
  query: string;
  searchOptionsOpen: boolean;
  role: string;
  kind: string;
  collection: Collection;
  collectionTitle: string;
  page: number;
  branches: string[];
};
type LibrarySessionState = SearchState & {
  selection: LibraryRoute;
  graph: GraphState;
  recent?: string[];
  reading: ReadingOptions;
  panelScroll: number;
  navigationScroll: number;
  scrolls: Record<string, number>;
  previousKey?: number;
};
type NavigateOptions = { focus?: boolean; reading?: LibrarySessionState };
type NavigationActions = {
  idle: () => IdleController;
  capture: (includeRecents?: boolean) => LibrarySessionState;
  apply: (saved: LibrarySessionState) => void;
  render: () => void;
  resetReader: () => void;
  resetScroll: (view: string) => void;
  resumeReading: (saved: LibrarySessionState) => void;
  visit: (id: string) => void;
};
type LibraryNavigationController = ReturnType<typeof LibraryNavigation.create>;
type LibraryApplication = {
  index: LibraryIndex;
  graph: LibraryGraphController;
  idle: IdleController;
  navigate: Navigate;
  readonly selection: LibraryRoute;
  readonly recents: string[];
};
declare var knotLibrary: LibraryApplication;

// Only the existing Idle handoff is used by the Library and Graph.
interface IdleController {
  readonly active: boolean;
  readonly state: { running: boolean };
  enter(input: { seed: string; filters: LibraryFilters }): void;
  leave(): void;
}
declare const LibraryIdle: {
  create(
    index: LibraryIndex,
    graph: LibraryGraphController,
    actions: {
      exit: () => void;
      read: (card: { sourceId: string; revision: string }) => void;
    },
  ): IdleController;
};
