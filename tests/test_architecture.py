"""Dependency direction and frozen public retrieval behaviour."""

from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.util
import json
import os
import subprocess
import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import pytest
from retrieval_fixture import SEED, make_fixture

from knot.discovery import discover, gather
from knot.interfaces.note_cli import DELEGATES
from knot.retrieval import Policy, retrieve, serialise

SOURCE = Path(__file__).resolve().parents[1] / 'src/knot'
OWNERS = {
    'rdf': 'graph.rdf',
    'storage': 'shared.storage',
    'vocabulary': 'shared.vocabulary',
    'review_state': 'graph.review_state',
    'ranking': 'retrieval_engine.ranking',
    'response': 'retrieval_engine.response',
    'retrieval_context': 'retrieval_engine.context',
    'retrieval_policy': 'retrieval_engine.policy',
    'evidence': 'retrieval_engine.evidence',
    'graph_retrieval': 'retrieval_engine.graph',
    'search': 'retrieval_engine.search',
    'selection': 'retrieval_engine.selection',
    'source_selection': 'retrieval_engine.source_selection',
}


def module_path(module):
    return SOURCE / (OWNERS.get(module, module).replace('.', '/') + '.py')


def _imports(tree: ast.AST, package: str) -> set[str]:
    """Include deferred imports, module imports and relative import forms."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = importlib.util.resolve_name('.' * node.level + (node.module or ''), package)
            names.update(f'{base}.{name.name}' for name in node.names)
        elif isinstance(node, ast.Import):
            names.update(name.name for name in node.names)
    return {name for name in names if name.startswith('knot.')}


def dependencies(path: Path, source: Path | None = None) -> set[str]:
    package = '.'.join(path.parent.relative_to((source or SOURCE).parent).parts)
    return _imports(ast.parse(path.read_text()), package)


def in_modules(name: str, modules: set[str]) -> bool:
    """Match whole names, including imports of a member from a module."""
    return any(name == module or name.startswith(module + '.') for module in modules)


def _dependency_graph(source: Path) -> dict[str, set[str]]:
    """Include local imports, type references and the CLI's lazy module table."""
    files = {
        '.'.join(path.relative_to(source.parent).with_suffix('').parts).removesuffix(
            '.__init__'
        ): path
        for path in source.rglob('*.py')
    }
    graph = {module: set() for module in files}
    for module, path in files.items():
        for name in dependencies(path, source):
            # A from-import can name either a submodule or one of its members.
            target = name if name in files else name.rpartition('.')[0]
            assert target in files, (module, name)
            graph[module].add(target)
    if 'knot.interfaces.note_cli' in graph:
        for target, _, _ in DELEGATES.values():
            assert target in graph, target
            graph['knot.interfaces.note_cli'].add(target)
    return graph


def _package_graph(modules: dict[str, set[str]]) -> dict[str, set[str]]:
    packages: dict[str, set[str]] = {}
    for module, targets in modules.items():
        owner = module.removeprefix('knot.').partition('.')[0]
        dependencies = packages.setdefault(owner, set())
        for target in targets:
            package = target.removeprefix('knot.').partition('.')[0]
            if package != owner:
                dependencies.add(package)
    return packages


def _assert_acyclic(graph: dict[str, set[str]]) -> None:
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        pytest.fail('Circular dependency ' + ' → '.join(error.args[1]))


def responses(root):
    for mode in ('graph', 'text', 'hybrid'):
        for budget in (4000, 12000):
            yield (
                f'{mode}-{budget}',
                retrieve(root, SEED, Policy(max_chars=budget), question='Orion retries', mode=mode),
            )
    yield 'graph-unranked', retrieve(root, SEED)
    yield 'accepted-only', retrieve(root, SEED, Policy(accepted_only=True))
    yield 'discovery', discover(root, 'Orion retries')
    yield 'gather', gather(root, [SEED], 'Orion retries')


class TestArchitecture:
    def test_dependency_checks_resolve_aliases_and_deferred_imports(self):
        tree = ast.parse(
            'import knot.graph.query as adapter\n'
            'from ..graph import query\n'
            'def load():\n'
            '    from ..graph.query import load_store as fetch\n'
            '    from . import notes\n'
        )
        assert _imports(tree, 'knot.writing') == {
            'knot.graph.query',
            'knot.graph.query.load_store',
            'knot.writing.notes',
        }

    @pytest.mark.parametrize(
        'statement',
        [
            'import knot.retrieval_engine.discovery as d',
            'from knot.retrieval_engine.discovery import discover as d',
            'from knot.retrieval_engine import discovery as d',
            'from . import discovery as d',
        ],
    )
    def test_dependency_boundaries_match_whole_module_names(self, statement):
        tree = ast.parse(f'def load():\n    {statement}')
        (name,) = _imports(tree, 'knot.retrieval_engine')
        assert in_modules(name, {'knot.retrieval_engine.discovery'})
        assert not in_modules(name, {'knot.retrieval_engine.discover'})

    def test_module_and_package_dependencies_are_acyclic(self):
        graph = _dependency_graph(SOURCE)
        _assert_acyclic(graph)
        _assert_acyclic(_package_graph(graph))

    def test_detects_package_cycle_without_a_module_cycle(self, tmp_path):
        source = tmp_path / 'knot'
        for name in ('first', 'second'):
            (source / name).mkdir(parents=True)
            (source / name / 'model.py').touch()
        (source / 'first/client.py').write_text('def read():\n    from ..second import model\n')
        (source / 'second/client.py').write_text(
            'from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import knot.first.model as m\n\ndef read(): pass\n'
        )
        graph = _dependency_graph(source)
        _assert_acyclic(graph)
        with pytest.raises(CycleError, match='cycle'):
            TopologicalSorter(_package_graph(graph)).prepare()
        (source / 'first/model.py').write_text('from ..second.client import read\n')
        with pytest.raises(CycleError, match='cycle'):
            TopologicalSorter(_dependency_graph(source)).prepare()

    def test_text_client_is_an_outward_facing_adapter(self):
        client = 'knot.interfaces.text_client'
        for path in SOURCE.rglob('*.py'):
            imports = dependencies(path)
            if path == SOURCE / 'interfaces/text_client.py':
                assert not any(
                    name.split('.')[1] in {'interfaces', '_compat'}
                    or name.rsplit('.', 1)[-1].startswith('_')
                    for name in imports
                ), path
            else:
                assert not any(
                    name == client or name.startswith(client + '.') for name in imports
                ), path

    def test_evidence_verification_is_independent_of_clients(self):
        for path in SOURCE.rglob('*.py'):
            if path.parent.name in {'_compat', 'retrieval_engine'}:
                continue
            imports = dependencies(path)
            assert not any(name.startswith('knot.retrieval_engine.evidence') for name in imports), (
                path
            )
            assert 'knot.retrieval_engine.context._labels' not in imports, path
        for path in (SOURCE / 'evidence').glob('*.py'):
            assert all(
                name.startswith(('knot.shared.', 'knot.evidence.')) for name in dependencies(path)
            ), path

    def test_note_projection_cannot_reenter_the_query_adapter(self):
        for path in SOURCE.rglob('*.py'):
            assert 'knot.graph.query.identity_bindings' not in dependencies(path), path
        for module in (
            'writing.notes',
            'graph.note_sources',
            'graph.note_projection',
            'graph.note_entities',
            'writing.sources',
            'writing.navigation',
            'graph.assertions',
        ):
            for name in dependencies(module_path(module)):
                assert not (name + '.').startswith('knot.graph.query.'), module
                if module == 'graph.assertions':
                    assert name.split('.')[1] != 'writing', module

    def test_authoring_core_does_not_depend_on_terminal_interfaces(self):
        for path in (SOURCE / 'writing').rglob('*.py'):
            forbidden = {'knot.interfaces'}
            if path.stem in {'drafts', 'source_choices', 'notes', 'navigation'}:
                forbidden |= {
                    'knot.writing.authoring',
                    'knot.writing.curation_workflow',
                    'knot.writing.console',
                }
            for name in dependencies(path):
                assert not in_modules(name, forbidden), (path, name)

    def test_mcp_clients_and_tools_do_not_import_server_dispatch(self):
        server = 'knot.interfaces.mcp_server'
        adapters = (SOURCE / 'interfaces').glob('mcp_*.py')
        for path in (*adapters, module_path('interfaces.investigation')):
            if path != module_path('interfaces.mcp_server'):
                for name in dependencies(path):
                    assert not in_modules(name, {server}), (path, name)

    def test_git_checks_do_not_depend_on_sync_dispatch(self):
        for module in ('writing.git', 'writing.reconciliation'):
            for name in dependencies(module_path(module)):
                assert not in_modules(name, {'knot.writing.sync'}), (module, name)

    def test_all_legacy_modules_resolve_to_their_implementation(self):
        for path in (SOURCE / '_compat').glob('*.py'):
            if path.stem == '__init__':
                continue
            imports = [
                (node.module, alias.name)
                for node in ast.walk(ast.parse(path.read_text()))
                if isinstance(node, ast.ImportFrom)
                for alias in node.names
                if alias.asname == '_implementation'
            ]
            assert len(imports) == 1, path.name
            package, name = imports[0]
            assert importlib.import_module(f'knot.{path.stem}') is importlib.import_module(
                f'{package}.{name}'
            )

    @pytest.mark.integration
    def test_legacy_module_commands_still_start(self, subtests):
        for module in (
            'inventory',
            'migrate',
            'knowledge',
            'query',
            'retrieval',
            'note_cli',
            'quality',
            'curation',
            'benchmark',
            'mcp_server',
            'review',
            'visualise',
        ):
            with subtests.test(module=module):
                result = subprocess.run(
                    [sys.executable, '-m', f'knot.{module}', '--help'],
                    env={**os.environ, 'PYTHONPATH': str(SOURCE.parent)},
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert result.returncode == 0, result.stderr
                assert 'usage:' in result.stdout

    def test_package_root_contains_only_initialisation(self):
        assert sorted(p.name for p in SOURCE.iterdir() if p.is_file()) == ['__init__.py']

    def test_implementations_do_not_import_compatibility_modules(self):
        legacy = {p.stem for p in (SOURCE / '_compat').glob('*.py')} - {'__init__'}
        assert legacy
        aliases = {f'knot.{name}' for name in legacy}
        for path in SOURCE.rglob('*.py'):
            if '_compat' in path.parts:
                continue
            for name in dependencies(path):
                assert not in_modules(name, aliases | {'knot._compat'}), (path, name)

    def test_legacy_imports_share_the_same_implementation(self):
        for legacy, owner in {
            'note_sources': 'graph.note_sources',
            'search': 'retrieval_engine.search',
            'selection': 'retrieval_engine.selection',
            'source_selection': 'retrieval_engine.source_selection',
            'discovery': 'retrieval_engine.discovery',
            'discovery_score': 'retrieval_engine.discovery_score',
            'review': 'reviewing.writer',
        }.items():
            assert importlib.import_module(f'knot.{legacy}') is importlib.import_module(
                f'knot.{owner}'
            )
        owners = {
            'access': {'graph.access': ['AccessScope']},
            'interfaces.authoring_cli': {'writing.authoring': ['choose_draft', 'run_workflow']},
            'interfaces.curation_cli': {
                'writing.curation_workflow': ['select_sources', 'prepare_curation', 'edit_curation']
            },
            'authoring': {'writing.drafts': ['new_draft', 'publish_draft', 'draft_warnings']},
            'reviewing.state': {
                'graph.review_state': ['read_events', 'replay_reviews', 'fingerprint']
            },
            'retrieval_engine.search': {'retrieval_policy': ['Limits']},
            'notes': {'evidence.revisions': ['list_notes', 'read_note', 'note_history']},
            'inventory': {'storage': ['atomic_json', 'digest']},
            'knowledge': {'vocabulary': ['KINDS', 'TYPES', 'local_name']},
            'review': {'review_state': ['apply_reviews', 'fingerprint', 'inspect_assertion']},
            'search': {
                'ranking': ['tokens', '_Question'],
                'retrieval_engine.sections': ['_sections'],
                'retrieval_engine.packages': ['_packages'],
            },
            'quality': {
                'diagnostics.reports': ['compare_reports'],
                'diagnostics.names': ['name_warnings'],
            },
            'retrieval': {
                'response': ['serialise', '_measure', '_prune', '_quotation'],
                'retrieval_context': ['lookup', '_prepare'],
                'retrieval_policy': ['Policy'],
                'evidence': ['_Evidence'],
                'graph_retrieval': ['_retrieve'],
            },
        }
        for legacy, modules in owners.items():
            facade = importlib.import_module(f'knot.{legacy}')
            for module, names in modules.items():
                owner = importlib.import_module(f'knot.{OWNERS.get(module, module)}')
                for name in names:
                    assert getattr(facade, name) is getattr(owner, name)

    def test_lower_layers_do_not_import_retrieval_facade(self):
        for path in SOURCE.rglob('*.py'):
            if path.parent.name in {'interfaces', 'diagnostics', '_compat'}:
                continue
            for name in dependencies(path):
                assert not in_modules(name, {'knot.retrieval', 'knot.retrieval_engine.service'}), (
                    path,
                    name,
                )

    def test_shared_leaves_have_no_application_dependencies(self):
        allowed = {
            'storage': set(),
            'shared.rdf': set(),
            'vocabulary': set(),
            'response': set(),
            'ranking': {'vocabulary'},
            'review_state': {'rdf', 'storage', 'graph.review_order', 'graph.review_event'},
            'graph.review_event': {'rdf', 'graph.review_order', 'graph.relationships'},
            'graph.relationships': {'rdf'},
            'curating.rules': {'rdf', 'graph.relationships'},
            'graph.review_order': {'storage'},
            'reviewing.state': {'review_state'},
            'reviewing.incoming': {'graph.review_event'},
            'reviewing.order': {'graph.review_order'},
            'retrieval_policy': set(),
        }
        for module, owners in allowed.items():
            permitted = {f'knot.{OWNERS.get(d, d)}' for d in owners}
            for name in dependencies(module_path(module)):
                assert in_modules(name, permitted), (module, name)

    def test_retrieval_engines_do_not_depend_on_discovery_or_interfaces(self):
        forbidden = {
            'discovery',
            'discovery_score',
            'retrieval',
            'mcp_server',
            'retrieval_engine.discovery',
            'retrieval_engine.discovery_score',
            'retrieval_engine.cli',
            'retrieval_engine.service',
            'interfaces.mcp_server',
        }
        for module in (
            'graph_retrieval',
            'search',
            'retrieval_engine.routing',
            'retrieval_engine.sections',
            'retrieval_engine.packages',
            'selection',
            'source_selection',
        ):
            for name in dependencies(module_path(module)):
                assert not in_modules(name.removeprefix('knot.'), forbidden | {'interfaces'}), (
                    module,
                    name,
                )

    @pytest.mark.integration
    def test_frozen_wire_responses(self, subtests, tmp_path):
        # Recorded before moving code. Includes ordering, budgets and exact Unicode JSON.
        expected = json.loads(Path(__file__).with_name('retrieval_wire_hashes.json').read_text())
        root = tmp_path
        make_fixture(root)
        for name, result in responses(root):
            with subtests.test(name=name):
                wire = serialise(result)
                assert hashlib.sha256(wire.encode()).hexdigest() == expected[name]
