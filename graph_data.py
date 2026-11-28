"""Convert current indexed files into graph nodes and automatically derived groups."""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath


VENDOR_DIRECTORIES = {'third_party', 'third-party', 'vendor', 'vendored', 'external', 'node_modules', 'site-packages'}
PROJECT_COLORS = ('#2563eb', '#0891b2', '#6366f1', '#0f766e', '#7c3aed', '#0284c7')
DEPENDENCY_COLORS = ('#b45309', '#c2410c', '#a16207', '#be185d', '#92400e')


def truth(value):
    return value is True or str(value).lower() == 'true'


class Grouping:
    """Use module paths, vendor directories and current provenance declarations."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.vendor_roots = set()
        self.groups = {}
        for filename in ('THIRD_PARTY_NOTICES.md', 'NOTICE.md', 'NOTICE'):
            notice = self.root / filename
            if not notice.is_file():
                continue
            for line in notice.read_text(encoding='utf-8-sig').splitlines():
                if not line.lstrip().startswith(('- ', '* ')):
                    continue
                for declared in re.findall(r'`([^`]+/)`', line):
                    parts = PurePosixPath(declared).parts
                    if not parts or '..' in parts or PurePosixPath(declared).is_absolute():
                        continue
                    if not (self.root / declared).is_dir():
                        continue
                    vendor = self.vendor_directory(declared) or parts[0]
                    self.vendor_roots.add(vendor)

    @staticmethod
    def vendor_directory(path):
        parts = PurePosixPath(path).parts
        for index, part in enumerate(parts[:-1]):
            if part.lower() in VENDOR_DIRECTORIES:
                return '/'.join(parts[:index + 2])
        return None

    def vendor_root(self, path):
        nested = self.vendor_directory(path)
        if nested:
            return nested
        candidates = [prefix for prefix in self.vendor_roots if path.startswith(prefix + '/')]
        return max(candidates, key=len) if candidates else None

    def assign(self, path, kind, is_test=False):
        if path == '<python-builtins>':
            key, name, category = 'stdlib', 'Python standard library', 'stdlib'
        elif not path:
            if kind == 'Package':
                key, name, category = 'packages', 'Python packages', 'dependency'
            else:
                key, name, category = 'interfaces', 'Indexed HTTP targets', 'interfaces'
        elif vendor := self.vendor_root(path):
            key, name, category = 'dependency:' + vendor, PurePosixPath(vendor).name, 'dependency'
        else:
            parts = PurePosixPath(path).parts
            is_test = is_test or 'tests' in parts or PurePosixPath(path).name.startswith('test_')
            if is_test and len(parts) > 1:
                module = '/'.join(parts[:-1])
            elif len(parts) <= 2:
                module = PurePosixPath(path).with_suffix('').as_posix()
                if module.endswith('/__init__'):
                    module = module[:-len('/__init__')]
            else:
                module = '/'.join(parts[:2])
            key, name, category = 'project:' + module, module.replace('/', ' / '), 'project'
        if key not in self.groups:
            palette = DEPENDENCY_COLORS if category == 'dependency' else PROJECT_COLORS
            index = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(palette)
            self.groups[key] = dict(id=key, name=name, category=category,
                                    color=palette[index] if category not in ('stdlib', 'interfaces') else '#64748b',
                                    defaultEnabled=category in ('project', 'dependency') and not is_test,
                                    isTest=bool(is_test))
            if category == 'project':
                top = PurePosixPath(path).parts
                self.groups[key]['lane'] = 'project:' + top[0] if len(top) > 1 else 'project:root'
                self.groups[key]['laneName'] = top[0] if len(top) > 1 else 'Root modules'
        return key

    def present_groups(self, nodes):
        present = {node['group'] for node in nodes}
        order = {'project': 0, 'interfaces': 1, 'stdlib': 2, 'dependency': 3}
        return sorted((group for key, group in self.groups.items() if key in present),
                      key=lambda group: (order[group['category']], group['isTest'], group['name'].casefold()))


def assemble_graph(raw, root):
    root = Path(root).resolve()
    grouping = Grouping(root)
    path_cache = {}

    def current_path(path):
        if not path or path == '<python-builtins>':
            return path or ''
        if path not in path_cache:
            candidate = (root / path.replace('\\', '/')).resolve()
            try:
                relative = candidate.relative_to(root).as_posix()
            except ValueError:
                relative = None
            path_cache[path] = relative if relative and candidate.is_file() else None
        return path_cache[path]

    nodes, modules, lookup = {}, {}, {}
    for row in raw['nodes']:
        identity, labels, name, qualified, path, line, end, entry, test = row
        path = current_path(path)
        if path is None:
            continue  # Deleted files must not survive an older index generation.
        kind = json.loads(labels)[0]
        family = grouping.assign(path, kind, truth(test))
        if path and path != '<python-builtins>':
            module_id = 'file:' + path
            if module_id not in nodes:
                nodes[module_id] = dict(id=module_id, name=path, path=path, group=family,
                                        kind='Module', entry=False, test=truth(test), symbols=[])
                modules[path] = module_id
            if kind in ('File', 'Module'):
                lookup[identity] = module_id
                continue
        else:
            module_id = None
        if kind not in ('Function', 'Method', 'Class', 'Route', 'Package', 'Process', 'Image'):
            continue
        node_id = 'symbol:' + qualified
        nodes[node_id] = dict(id=node_id, name=name, qualified=qualified, path=path,
                              line=int(line or 0), end=int(end or 0), kind=kind, group=family,
                              entry=truth(entry), module=module_id, test=truth(test))
        lookup[identity] = node_id
        if module_id:
            nodes[module_id]['symbols'].append(node_id)
            nodes[module_id]['entry'] |= truth(entry)
            nodes[module_id]['test'] |= truth(test)

    edges = []
    for source, target, relation, line, confidence, strategy in raw['edges']:
        if source in lookup and target in lookup:
            edges.append(dict(source=lookup[source], target=lookup[target], type=relation,
                              line=int(line or 0), confidence=confidence,
                              evidence='Codebase-memory' + (' · ' + strategy if strategy else '')))

    # Supplement unresolved Python imports with syntax evidence without executing code.
    import_maps, roots = {}, {}
    for path in modules:
        if not path.endswith('.py'):
            continue
        vendor = grouping.vendor_root(path)
        base = ''
        if vendor:
            directory = PurePosixPath(vendor)
            if (root / vendor / '__init__.py').is_file():
                base = directory.parent.as_posix()
                if base == '.':
                    base = ''
            else:
                base = vendor
        local = path[len(base) + 1:] if base else path
        module_name = local[:-3].replace('/', '.')
        if module_name.endswith('.__init__'):
            module_name = module_name[:-9]
        import_maps.setdefault(base, {})[module_name] = modules[path]
        roots[path] = (base, module_name)

    failures, syntax_edges = [], set()
    for path, (base, module_name) in roots.items():
        try:
            tree = ast.parse((root / path).read_text(encoding='utf-8-sig'))
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(dict(path=path, error=type(exc).__name__))
            continue
        for item in ast.walk(tree):
            names = []
            if isinstance(item, ast.Import):
                names = [alias.name for alias in item.names]
            elif isinstance(item, ast.ImportFrom):
                prefix = item.module or ''
                if item.level:
                    parts = module_name.split('.')
                    if not path.endswith('/__init__.py'):
                        parts.pop()
                    parts = parts[:len(parts) - item.level + 1]
                    prefix = '.'.join(parts + ([prefix] if prefix else []))
                names = [prefix + '.' + alias.name for alias in item.names]
            for name in names:
                trimmed, target = name, None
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
                    family = grouping.assign('<python-builtins>' if package in sys.stdlib_module_names else '', 'Package')
                    target = 'import:' + package
                    nodes.setdefault(target, dict(id=target, name=package, path='', kind='Package', group=family, entry=False))
                key = (modules[path], target, name)
                if target == modules[path] or key in syntax_edges:
                    continue
                syntax_edges.add(key)
                edges.append(dict(source=modules[path], target=target, type='IMPORTS', line=item.lineno,
                                  evidence='Python AST import', imported=name))

    # Drop orphaned package/HTTP/builtin placeholders left by deleted callers.
    referenced = {edge[side] for edge in edges for side in ('source', 'target')}
    nodes = {key: node for key, node in nodes.items()
             if (node.get('path') and node['path'] != '<python-builtins>') or key in referenced}
    paths = set(modules)
    coverage = [item for item in raw['coverage'] if item['path'] in paths]
    return dict(project=raw['project'], root=raw['root'], indexedAt=raw['metadata']['generation'],
                groups=grouping.present_groups(nodes.values()), nodes=list(nodes.values()), edges=edges,
                coverage=coverage, importFailures=failures,
                notes=[
                    'This snapshot contains indexed code relationships and Python AST imports. Static calls are possible relationships, not recorded execution.',
                    'Dynamic dispatch, runtime imports, shell entry points, and HTTP routing can be incomplete. Entry markers come from the index.',
                    'Groups follow current module paths. Vendor directories and third-party notice declarations identify checked-in dependencies.',
                    'Deleted files and unused virtual targets are removed during export; only groups containing current nodes are shown.',
                    'Conversation archives, generated message files, binary assets, variables, and fields are omitted from the viewer.',
                ])
