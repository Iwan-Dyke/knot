// Read projection emitted by library_snapshot.py. These declarations are only
// used during development. They never ship as a second copy of the data.
type LibraryTheme = { id: string; label: string; status?: string };
type ThemeFolder = { id: string; title: string; notes: string[]; folders: ThemeFolder[] };
type NoteLink = { note: string; reason: string };
type NoteNavigation = { links: NoteLink[]; themes: LibraryTheme[]; declarations: unknown[] };
type NoteRevision = {
  revision: string;
  title: string;
  format: string;
  body_sha256: string;
  modified_at: string;
  author?: string;
  agent?: string;
  reason?: string;
};
type EvidencePin = {
  id?: string;
  revision: string;
  quote: string;
  locator?: { startLine?: number | string; characterOffset?: number | string };
  start_line?: number;
  character_offset?: number;
};
type Derivation = { method?: string; qualification?: string; sources: EvidencePin[] };
type LibrarySource = {
  note?: string;
  title?: string;
  author?: string;
  body: string;
  format: string;
  sha256: string;
  snapshot: string;
  text_path: string;
  text_sha256: string;
  derivation?: Derivation;
};
type LibraryItem = {
  id: string;
  title: string;
  kind?: string;
  aliases?: string[];
  themes?: LibraryTheme[];
  navigation?: NoteNavigation;
  revision?: string;
  body?: string;
  created_at?: string;
  modified_at?: string;
};
type LibraryNote = LibraryItem &
  Derivation & {
    entities: string[];
    author?: string;
    format: string;
    body: string;
    revision: string;
    navigation: NoteNavigation;
    history: NoteRevision[];
  };
type Classification = { origin?: string; status: string; rationale?: string; note?: string };
type LibraryEntity = LibraryItem & {
  types: string[];
  typing: Classification[];
  declaration?: { id: string; type: string; note: string; revision: string };
};
type ClaimEndpoint = { id: string; label: string; original_id?: string; original_label?: string };
type ClaimDetails = {
  id: string;
  predicate: string;
  status: string;
  origin: string;
  rationale: string;
  lifecycle: string;
  evidence: EvidencePin[];
};
type LibraryClaim = ClaimDetails & {
  relationship_label?: string;
  subject: ClaimEndpoint;
  object: ClaimEndpoint & {
    literal?: boolean;
    value?: string;
    datatype?: string;
    language?: string;
  };
  kind: string;
  themes: LibraryTheme[];
  evidence_accounts?: {
    id: string;
    relationship: string;
    qualification: string;
    reviewer: string;
  }[];
  classification?: Classification;
};
type HistoricalClaim = ClaimDetails & {
  subject: string;
  object: string;
  subject_label: string;
  object_label: string;
  display_subject?: string;
  display_object?: string;
};
type LibraryReview = {
  id: string;
  action: string;
  target: string;
  replacement_id?: string;
  reviewer: string;
  time: string;
  reason: string;
};
type LibraryRelation = {
  id: string;
  from: string;
  to: string;
  kind: 'link' | 'claim' | 'association';
  label: string;
  knowledge_kind?: string;
  status?: string;
  origin?: string;
  reason?: string;
  revision?: string;
  themes?: LibraryTheme[];
};
type ViewerPalette = { colors: Record<string, string>; fonts: Record<string, string> };
type PriorityLevel = 'normal' | 'important' | 'landmark';
type GraphPriorities = { automatic: boolean; records: Record<string, PriorityLevel> };
interface LibrarySnapshot {
  graph_priorities?: GraphPriorities;
  theme_folders?: Record<string, ThemeFolder[]>;
  manifest: {
    generated_at: string;
    fingerprint: string;
    history: string;
    boundary: string;
    counts: Record<string, number>;
  };
  palette: ViewerPalette;
  notes: Record<string, LibraryNote>;
  entities: Record<string, LibraryEntity>;
  claims: Record<string, LibraryClaim>;
  query_types?: Record<string, string[]>;
  relations: LibraryRelation[];
  sources: Record<string, LibrarySource>;
  bodies: Record<string, { text: string; html: Record<string, string> }>;
  themes: LibraryTheme[];
  reviews: LibraryReview[];
  identity_proposals?: Record<string, IdentityProposal>;
  identity_reviews?: IdentityReview[];
  historical_claims: Record<string, HistoricalClaim>;
  initial_search?: string;
  initial_record?: string;
  authoring?: { base: string; token: string; demo?: boolean; review?: { predicates: string[] } };
}
