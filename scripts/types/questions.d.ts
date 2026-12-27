// The URL describes a guided question. No SPARQL text or evidence is executed from a URL.
type QuestionField = 'subject' | 'predicate' | 'object';
// Slot 0 is the subject. Each numbered condition binds a new slot.
type QuestionStep = { from: number; predicate: string; reverse?: boolean; target?: string };
type QuestionSpec = {
  ask: string;
  subject?: string;
  predicate?: string;
  object?: string;
  review?: string;
  origin?: string;
  steps?: QuestionStep[];
};
type QuestionRequest = QuestionSpec & { record?: string; revision?: string };
type QuestionClaim = Pick<
  LibraryClaim,
  'id' | 'subject' | 'predicate' | 'object' | 'status' | 'lifecycle' | 'origin' | 'evidence'
> &
  Partial<LibraryClaim>;
type QuestionInput = {
  claims: Record<string, QuestionClaim>;
  notes: Record<string, { revision: string }>;
  sources: Record<string, Partial<LibrarySource>>;
  query_types?: Record<string, string[]>;
};
type QuestionRow = {
  claim: QuestionClaim;
  pins: EvidencePin[];
  path?: number;
  step?: number;
  group?: number;
};
type QuestionResult = { rows: QuestionRow[]; partial: boolean; width?: number };
type QuestionState = { page: number; selected: number; expanded: number[]; refine?: boolean };
type QuestionChoice = { key: string; name: string; count: number; hints?: string[] };
type QuestionIndex = ReturnType<typeof LibraryQuestionModel.create>;
type SelectTerm = { value: string; type: string; datatype?: string; language?: string };
type SelectResult = { columns: string[]; rows: (SelectTerm | null)[][]; partial: boolean };
