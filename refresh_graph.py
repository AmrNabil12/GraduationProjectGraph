"""Save the latest completed watcher snapshot in index.html before publishing."""
import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path

from server import GraphCache, IndexClient, IndexUnavailable


DATA_SCRIPT = re.compile(
    r'(<script\b[^>]*\bid=["\']graph-data["\'][^>]*>)(.*?)(</script\s*>)',
    re.IGNORECASE | re.DOTALL,
)


def stable_graph(graph):
    """Exclude connection state so repeated pushes do not create empty updates."""
    snapshot = {key: value for key, value in graph.items() if key not in {'live', 'version'}}
    nodes, edges = snapshot.get('nodes'), snapshot.get('edges')
    if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
        raise ValueError('The watcher did not return a populated graph snapshot.')
    identities = [node['id'] for node in nodes]
    if len(set(identities)) != len(identities):
        raise ValueError('The graph contains duplicate node identities.')
    known = set(identities)
    if any(edge['source'] not in known or edge['target'] not in known for edge in edges):
        raise ValueError('The graph contains relationships with missing endpoints.')
    snapshot['nodes'] = sorted(nodes, key=lambda node: node['id'])
    snapshot['edges'] = sorted(edges, key=lambda edge: json.dumps(edge, sort_keys=True))
    for key in ('coverage', 'importFailures'):
        if key in snapshot:
            snapshot[key] = sorted(snapshot[key], key=lambda item: json.dumps(item, sort_keys=True))
    return snapshot


def save_snapshot(page, graph):
    """Replace only embedded graph JSON, preserving the existing HTML viewer."""
    page = Path(page)
    text = page.read_text(encoding='utf-8')
    matches = list(DATA_SCRIPT.finditer(text))
    if len(matches) != 1:
        raise ValueError('index.html must contain exactly one graph-data script.')
    match = matches[0]
    snapshot = stable_graph(graph)
    existing = stable_graph(json.loads(match.group(2)))
    if existing == snapshot:
        return False
    # A source-code label must never terminate the surrounding HTML script.
    encoded = json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'), sort_keys=True).replace('<', '\\u003c')
    updated = text[:match.start(2)] + '\n' + encoded + '\n' + text[match.end(2):]
    temporary = page.with_name(f'.{page.name}.{uuid.uuid4().hex}.tmp')
    try:
        temporary.write_text(updated, encoding='utf-8', newline='\n')
        os.replace(temporary, page)
    finally:
        temporary.unlink(missing_ok=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', type=Path, default=Path(__file__).with_name('index.html'))
    parser.add_argument('--project', default='D-GraduationProject')
    parser.add_argument('--source-root', type=Path, default=Path(os.environ.get('GRAPH_SOURCE_ROOT', 'D:/GraduationProject')))
    parser.add_argument('--cbm-url', default='http://127.0.0.1:9749')
    args = parser.parse_args()
    try:
        client = IndexClient(args.cbm_url, args.project, args.source_root)
        graph = json.loads(GraphCache(client).get())
        if graph.get('project') != args.project:
            raise ValueError('The returned snapshot belongs to a different project.')
        if not graph.get('live', {}).get('watcherRunning'):
            raise IndexUnavailable('The codebase-memory watcher is stopped. Start it before publishing.')
        changed = save_snapshot(args.page, graph)
        action = 'Saved the current watcher snapshot' if changed else 'The saved snapshot is already current'
        print(f'{action}: {len(graph["nodes"])} nodes, {len(graph["edges"])} relationships; indexed {graph["indexedAt"]}.')
        return 0
    except (IndexUnavailable, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f'ERROR: Cannot refresh index.html: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
