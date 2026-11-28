"""Convert indexed code relationships into the explorer data model."""
import ast
import json
import sys
from pathlib import Path

groups = {
    'application': ('Application', '#2563eb'),
    'worker': ('RunPod worker', '#0891b2'),
    'tooling': ('Scripts and workflows', '#6366f1'),
    'tests': ('Tests', '#a16207'),
    'analysis': ('Workspace analysis scripts', '#78716c'),
    'trellis': ('TRELLIS.2 · dependency', '#b45309'),
    'cumesh': ('CuMesh · dependency', '#c2410c'),
    'triposr': ('TripoSR · dependency', '#7c3aed'),
    'packages': ('Python packages · dependency', '#be185d'),
    'stdlib': ('Python standard library', '#64748b'),
    'mirror': ('Worker checkout copy', '#6b7280'),
    'interfaces': ('Indexed HTTP targets', '#0f766e'),
}


def group(path):
    if path == '<python-builtins>':
        return 'stdlib'
    if '/scratch/CuMesh/' in path:
        return 'cumesh'
    if '/scratch/TRELLIS.2/' in path:
        local = path.split('/scratch/TRELLIS.2/')[1]
        return 'mirror' if local.startswith(('runpod/', 'tests/')) else 'trellis'
    if path.startswith('antigravity_notes/'):
        return 'analysis'
    if path.startswith('tsr/'):
        return 'triposr'
    if path.startswith('tests/'):
        return 'tests'
    if path.startswith('runpod/'):
        return 'worker'
    if path.startswith(('.github/', 'blender_scripts/', 'graph_viewer/')):
        return 'tooling'
    if path.startswith('weights/'):
        return 'tooling'
    return 'application'



def assemble_graph(raw, root):
    root = Path(root)
    nodes = {}
    modules = {}
    lookup = {}
    for row in raw['nodes']:
        identity, labels, name, qualified, path, line, end, entry, test = row
        kind = json.loads(labels)[0]
        if path and path != '<python-builtins>':
            module_id = 'file:' + path
            if module_id not in nodes:
                shown = path.split('/scratch/')[-1] if '/scratch/' in path else path
                nodes[module_id] = dict(id=module_id, name=shown, path=path, group=group(path), kind='Module', entry=False, symbols=[])
                modules[path] = module_id
            if kind in ('File', 'Module'):
                lookup[identity] = module_id
                continue
        else:
            module_id = None
        if kind not in ('Function', 'Method', 'Class', 'Route', 'Package', 'Process', 'Image'):
            continue
        node_id = 'symbol:' + qualified
        family = group(path) if path else ('packages' if kind == 'Package' else 'interfaces')
        nodes[node_id] = dict(id=node_id, name=name, qualified=qualified, path=path, line=int(line or 0), end=int(end or 0),
                              kind=kind, group=family, entry=entry == 'true', module=module_id, test=test == 'true')
        lookup[identity] = node_id
        if module_id:
            nodes[module_id]['symbols'].append(node_id)
            nodes[module_id]['entry'] |= entry == 'true'

    edges = []
    for source, target, relation, line, confidence, strategy in raw['edges']:
        if source in lookup and target in lookup:
            edges.append(dict(source=lookup[source], target=lookup[target], type=relation, line=int(line or 0),
                              confidence=confidence, evidence='Codebase-memory' + (' · ' + strategy if strategy else '')))

    # Supplement unresolved Python imports with syntax evidence. No package code is executed.
    import_maps = {}
    roots = {}
    for path in modules:
        if not path.endswith('.py'):
            continue
        if '/scratch/TRELLIS.2/' in path:
            base, local = path.split('/scratch/TRELLIS.2/', 1)
            base += '/scratch/TRELLIS.2'
            if local.startswith('o-voxel/'):
                base += '/o-voxel'
                local = local[len('o-voxel/'):]
        elif '/scratch/CuMesh/' in path:
            base, local = path.split('/scratch/CuMesh/', 1)
            base += '/scratch/CuMesh'
        else:
            base, local = '', path
        module_name = local[:-3].replace('/', '.')
        if module_name.endswith('.__init__'):
            module_name = module_name[:-9]
        import_maps.setdefault(base, {})[module_name] = modules[path]
        roots[path] = (base, module_name)

    failures = []
    syntax_edges = set()
    for path, (base, module_name) in roots.items():
        try:
            tree = ast.parse((root / path).read_text(encoding='utf-8-sig'))
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(dict(path=path, error=type(exc).__name__))
            continue
        for item in ast.walk(tree):
            names = []
            if isinstance(item, ast.Import):
                names = [a.name for a in item.names]
            elif isinstance(item, ast.ImportFrom):
                prefix = item.module or ''
                if item.level:
                    parts = module_name.split('.')
                    if not path.endswith('/__init__.py'):
                        parts.pop()
                    parts = parts[:len(parts) - item.level + 1]
                    prefix = '.'.join(parts + ([prefix] if prefix else []))
                names = [prefix + '.' + a.name for a in item.names]
            for name in names:
                trimmed = name
                target = None
                while trimmed:
                    target = import_maps.get(base, {}).get(trimmed)
                    if target is None:
                        target = next((mapping[trimmed] for mapping in import_maps.values() if trimmed in mapping), None)
                    if target:
                        break
                    trimmed = trimmed.rpartition('.')[0]
                if not target:
                    package = name.split('.')[0]
                    if not package or package == '*':
                        continue
                    family = 'stdlib' if package in sys.stdlib_module_names else 'packages'
                    target = 'import:' + package
                    nodes.setdefault(target, dict(id=target, name=package, path='', kind='Package', group=family, entry=False))
                key = (modules[path], target, name)
                if target == modules[path] or key in syntax_edges:
                    continue
                syntax_edges.add(key)
                edges.append(dict(source=modules[path], target=target, type='IMPORTS', line=item.lineno,
                                  evidence='Python AST import', imported=name))

    paths = set(modules)
    coverage = [p for p in raw['coverage'] if p['path'] in paths]
    data = dict(project=raw['project'], root=raw['root'], indexedAt=raw['metadata']['generation'],
                groups=[dict(id=k, name=v[0], color=v[1]) for k, v in groups.items()],
                nodes=list(nodes.values()), edges=edges, coverage=coverage, importFailures=failures,
                notes=[
                    'This snapshot contains indexed code relationships and Python AST imports. Static calls are possible relationships, not recorded execution.',
                    'Dynamic dispatch, runtime imports, shell entry points, and HTTP routing can be incomplete. Entry markers come from the index.',
                    'Application and RunPod modules use the workspace files. The nested RunPod checkout is available as a separate copy.',
                    'Third-party groups are assigned from repository paths. Python package imports identify boundaries; package internals are included only when indexed.',
                    'Conversation archives, generated message files, binary assets, variables, and fields are omitted from the viewer.',
                ])
    return data
