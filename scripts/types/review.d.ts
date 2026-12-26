type IdentityProposal = {
  id: string;
  label: string;
  source: string;
  entity: string;
  rationale: string;
  revision: string;
  claims: string[];
};
type IdentityReview = LibraryReview & {
  proposal: string;
  source: string;
  label: string;
  entity: string;
  previous_entity: string;
  citations: string[];
};
type ReviewRoute = { queue: string; target?: string };
type ReviewState = {
  query: string;
  page: number;
  scroll: number;
  open: boolean[];
  selected?: string;
  groups?: { query: string; page: number; pages: Map<string, number> };
};
type ReviewItem = {
  id: string;
  title: string;
  detail: string;
  search: string;
} & (
  | { queue: 'claims'; claim: LibraryClaim }
  | { queue: 'identities'; match: IdentityProposal }
  | { queue: 'history'; event: LibraryReview | IdentityReview }
);
type PendingReview = Exclude<ReviewItem, { queue: 'history' }>;
type ReviewAction = 'accept' | 'reject' | 'correct';
type ReviewChange = Partial<
  Record<'subject' | 'object' | 'value' | 'predicate' | 'rationale' | 'entity', string>
>;
type ReviewSubmission = {
  kind: 'claim' | 'identity';
  action: ReviewAction;
  target: string;
  reviewer: string;
  reason: string;
  expected: string;
  change?: ReviewChange;
};
type ReviewReceipt = {
  id: string;
  action: ReviewAction;
  organisation?: 'stale';
  replacement_id?: string;
  proposal?: string;
  approval?: {
    manifest: LibrarySnapshot['manifest'];
    event: LibraryReview;
    historical: HistoricalClaim;
  };
};
type ReviewRefresh = (snapshot: LibrarySnapshot, route: LibraryRoute) => void;
type ReviewComplete = (
  snapshot: LibrarySnapshot,
  item: PendingReview,
  receipt?: ReviewReceipt,
) => void;
