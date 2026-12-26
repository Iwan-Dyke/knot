// The offline HTML embeds classic scripts in dependency order. Node loads
// the same pure modules via their CommonJS exports for the unit tests.
declare const filterGraph: typeof import('../../src/knot/presentation/graph_filters').filterGraph;
declare const initialFilters: typeof import('../../src/knot/presentation/graph_filters').initialFilters;
declare const entitySearchText: typeof import('../../src/knot/presentation/graph_filters').entitySearchText;
declare const matchesSearch: typeof import('../../src/knot/presentation/graph_filters').matchesSearch;
declare const LibraryModel: typeof import('../../src/knot/presentation/library_model');
declare const LibraryReviewModel: typeof import('../../src/knot/presentation/library_review_model');
declare const LibraryQuestionModel: typeof import('../../src/knot/presentation/library_question_model');
declare const LibraryQuestionPattern: typeof import('../../src/knot/presentation/library_question_pattern');
declare const LibraryQuestionFiles: typeof import('../../src/knot/presentation/library_question_files');
declare const LibrarySparql: typeof import('../../src/knot/presentation/library_sparql');
declare const LibraryDirectory: typeof import('../../src/knot/presentation/library_directory');
declare const LibraryNavigation: typeof import('../../src/knot/presentation/library_navigation');
declare const LibraryLayout: typeof import('../../src/knot/presentation/library_layout');
declare const LibraryGraphStyle: typeof import('../../src/knot/presentation/library_graph_style');
declare const LibraryMapLabels: typeof import('../../src/knot/presentation/library_map_labels');
declare const LibraryMapFocus: typeof import('../../src/knot/presentation/library_map_focus');
declare const LibraryMapLayout: typeof import('../../src/knot/presentation/library_map_layout');
declare const LibraryMapModel: typeof import('../../src/knot/presentation/library_map_model');
declare const planLibraryClusters: typeof import('../../src/knot/presentation/library_clusters');
declare const groupLibraryRecords: typeof planLibraryClusters.groupLibraryRecords;
declare const LibraryMapPriorities: typeof import('../../src/knot/presentation/library_map_priorities');
declare const createLibraryForces: typeof import('../../src/knot/presentation/library_forces');
declare const LibraryExploration: typeof import('../../src/knot/presentation/library_exploration');
declare const createLibraryMapModel: () => typeof LibraryMapModel;
declare const LibraryEditor: typeof import('../../src/knot/presentation/library_editor');
