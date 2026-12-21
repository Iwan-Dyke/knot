type BrowserPage = import('playwright').Page;
type BrowserSession = {
  page: BrowserPage;
  context: import('playwright').BrowserContext;
  assertClean(): void;
};
type ExampleIds = Record<
  | 'project'
  | 'concept'
  | 'garden'
  | 'cited_revision'
  | 'isolated'
  | 'reading'
  | 'curated'
  | 'trial'
  | 'tank'
  | 'volunteers'
  | 'decision'
  | 'trial_note'
  | 'decision_note'
  | 'observation'
  | 'synthesis',
  string
>;
type LibrarySession = BrowserSession & { folder: string; ids: ExampleIds };
type EditorIds = Record<'plain' | 'revision' | 'org' | 'curated', string>;
type EditorSession = BrowserSession & { folder: string } & ReturnType<
    typeof import('./fixtures.cjs').editor
  >;
type SavedRevision = {
  body: string;
  revision: string;
  format: string;
  navigation: {
    themes: { id: string; label: string }[];
    links: { note: string; reason: string }[];
  };
};

// Instrumentation installed in the page before the viewer starts.
declare var firstBase: Element;
declare var layoutStart: Point;
declare var injected: boolean | undefined;
declare var accountInjected: boolean | undefined;
declare var marks: number;
declare var prepared: number;
declare var started: number;
declare var fields: string[];
declare var layout: WorkerLayout;
declare var hold: boolean;
declare var release: () => void;
declare var supportsGL: boolean;
declare var probe: {
  workers: number;
  replies: number;
  frames: number[];
  pending: number;
  maxPending: number;
  nodes?: number;
  edges?: number;
  fields?: string[];
  aspect?: number;
  openingStep?: number;
  seeds?: number[];
  output?: number;
};
declare var centres: [number, number][];
