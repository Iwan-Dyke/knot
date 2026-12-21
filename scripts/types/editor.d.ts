// The optional local session is the sole owner of note reads and writes.
type EditorNavigation = Pick<NoteNavigation, 'links' | 'themes'>;
type EditorNote = {
  note: string;
  revision?: string;
  title: string | null;
  body: string;
  author: string | null;
  format: string;
  navigation?: EditorNavigation;
};
type EditorDraft = EditorNote & { creating: boolean };
type EditorFields = Pick<EditorNote, 'title' | 'body' | 'author' | 'format'> & {
  navigation: EditorNavigation;
};
type NoteSubmission = Pick<EditorNote, 'note' | 'title' | 'body'> & {
  navigation: EditorNavigation;
} & ({ author: string | null; format: string } | { expected: string });
type EditorReceipt = { note: string; revision: string };
type PriorityChoice = PriorityLevel | 'default';
type PrioritySubmission =
  | { record: string; priority: PriorityChoice; expected: PriorityChoice }
  | { automatic: boolean; expected: boolean };
type EditorError = Error & { status?: number; current?: EditorNote };
type EditorActions = {
  selection: () => LibraryRoute;
  refresh: (snapshot: LibrarySnapshot, note?: string | null) => void;
};
