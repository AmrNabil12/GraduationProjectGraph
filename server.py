"""Serve the graph viewer and read completed index generations from CBM's local API."""

import argparse
import hashlib
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from graph_data import assemble_graph


class IndexUnavailable(RuntimeError):
    pass


class IndexClient:
    def __init__(self, base_url, project, source_root, cache_directory=None):
        self.base_url = base_url.rstrip('/')
        self.project = project
        self.source_root = Path(source_root).resolve()
        cache = Path(cache_directory or os.environ.get('CBM_CACHE_DIR', Path.home() / '.cache/codebase-memory-mcp'))
        self.database = cache / (project + '.db')

    def request(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.base_url + path, data=data, headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=45) as response:
                return json.load(response)
        except (URLError, OSError, ValueError) as exc:
            raise IndexUnavailable('The codebase-memory API is unavailable. Keep the watcher running and try again.') from exc

    def tool(self, name, arguments):
        envelope = self.request('/rpc', {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': name, 'arguments': arguments},
        })
        result = envelope.get('result', {})
        if envelope.get('error') or result.get('isError'):
            raise IndexUnavailable(f'Codebase-memory could not run {name}.')
        value = result.get('structuredContent')
        if value is None:
            blocks = result.get('content', [])
            value = json.loads(next(block['text'] for block in blocks if block.get('type') == 'text'))
        if 'error' in value:
            raise IndexUnavailable(f'Codebase-memory {name} returned an error: {value["error"]}')
        return value

    def status(self):
        health = self.request('/api/project-health?' + urlencode({'name': self.project}))
        if health.get('status') != 'healthy':
            raise IndexUnavailable('The project index is unavailable or is being rebuilt.')
        stamp = [health.get('indexed_at'), health.get('nodes'), health.get('edges')]
        # The file stamp also catches incremental updates within the same timestamp.
        try:
            for path in (self.database, Path(str(self.database) + '-wal')):
                if path.exists():
                    stat = path.stat()
                    stamp.extend((stat.st_size, stat.st_mtime_ns))
        except OSError:
            pass
        version = hashlib.sha256(json.dumps(stamp).encode()).hexdigest()[:24]
        return {'version': version, 'indexedAt': health.get('indexed_at'),
                'watcherRunning': bool(health.get('watcher_running')),
                'watchRegistered': bool(health.get('watch_registered'))}

    def query_rows(self, query):
        rows = []
        cursor = None
        while True:
            arguments = {'project': self.project, 'query': query, 'format': 'json',
                         'max_rows': 1500, 'max_output_tokens': 50000}
            if cursor:
                arguments['cursor'] = cursor
            result = self.tool('query_graph', arguments)
            rows.extend(result['rows'])
            if not result.get('has_more'):
                return rows
            cursor = result.get('next_cursor')
            if not cursor:
                raise IndexUnavailable('The graph export was incomplete. Waiting for a consistent index.')

    def export(self):
        nodes = self.query_rows(
            'MATCH (n) WHERE n:File OR n:Module OR n:Function OR n:Method OR n:Class '
            'OR n:Package OR n:Route OR n:Process OR n:Image '
            'RETURN id(n), labels(n), n.name, n.qualified_name, n.file_path, '
            'n.start_line, n.end_line, n.is_entry_point, n.is_test'
        )
        extensions = {'.py', '.c', '.cpp', '.cu', '.cuh', '.h', '.cs', '.sh', '.yml', '.yaml', '.toml'}
        nodes = [row for row in nodes if
                 '/.system_generated/' not in row[4] and '/browser_sandbox/' not in row[4]
                 and (not row[4] or row[4] == '<python-builtins>' or Path(row[4]).suffix in extensions)]
        identities = {row[0] for row in nodes}
        edges = []
        for relation in ('CALLS', 'IMPORTS', 'HTTP_CALLS', 'CALL_REFERENCE', 'SPAWNS', 'INHERITS'):
            rows = self.query_rows(
                f'MATCH (a)-[r:{relation}]->(b) RETURN id(a), id(b), r.line, r.confidence, r.strategy'
            )
            edges.extend([row[0], row[1], relation, *row[2:]] for row in rows
                         if row[0] in identities and row[1] in identities)
        paths = sorted({row[4] for row in nodes if row[4] and row[4] != '<python-builtins>'})
        coverage = []
        generation = None
        for offset in range(0, len(paths), 100):
            page = self.tool('check_index_coverage', {
                'project': self.project, 'paths': paths[offset:offset + 100],
                'path_limit': 128, 'format': 'json', 'diagnostics': 'full',
            })
            generation = page['metadata']['generation']
            coverage.extend(path for path in page['paths'] if path['status'] != 'no_recorded_issue')
        raw = {'project': self.project, 'root': str(self.source_root), 'nodes': nodes, 'edges': edges,
               'coverage': coverage, 'metadata': {'generation': generation}}
        return assemble_graph(raw, self.source_root)


class GraphCache:
    def __init__(self, client):
        self.client = client
        self.lock = threading.Lock()
        self.version = None
        self.payload = None

    def get(self):
        with self.lock:
            for _ in range(2):
                before = self.client.status()
                if self.payload is not None and self.version == before['version']:
                    return self.payload
                graph = self.client.export()
                after = self.client.status()
                if before['version'] == after['version']:
                    graph['version'] = after['version']
                    graph['live'] = after
                    self.payload = json.dumps(graph, separators=(',', ':')).encode()
                    self.version = after['version']
                    return self.payload
            raise IndexUnavailable('The watcher updated the index during export. Retrying on the next refresh.')


class GraphServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, page, cache):
        super().__init__(address, GraphHandler)
        self.page = Path(page)
        self.cache = cache


class GraphHandler(BaseHTTPRequestHandler):
    def allowed_origin(self):
        origin = self.headers.get('Origin')
        port = self.server.server_port
        return origin is None or origin in {'null', f'http://127.0.0.1:{port}', f'http://localhost:{port}'}

    def send_payload(self, status, payload, content_type='application/json; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        origin = self.headers.get('Origin')
        if origin and self.allowed_origin():
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self.allowed_origin():
            self.send_payload(403, b'{"error":"Forbidden origin"}')
            return
        path = urlsplit(self.path).path
        try:
            if path in ('/', '/index.html'):
                self.send_payload(200, self.server.page.read_bytes(), 'text/html; charset=utf-8')
            elif path == '/api/status':
                self.send_payload(200, b'{"service":"graduation-project-graph","version":1}')
            elif path == '/api/graph-version':
                self.send_payload(200, json.dumps(self.server.cache.client.status()).encode())
            elif path == '/api/graph':
                self.send_payload(200, self.server.cache.get())
            else:
                self.send_payload(404, b'{"error":"Not found"}')
        except (IndexUnavailable, OSError, KeyError, ValueError, StopIteration) as exc:
            self.send_payload(503, json.dumps({'error': str(exc)}).encode())

    def log_message(self, fmt, *args):
        if len(args) > 1 and str(args[1]) != '200':
            super().log_message(fmt, *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', default='D-GraduationProject')
    parser.add_argument('--source-root', type=Path, default=Path('D:/GraduationProject'))
    parser.add_argument('--cbm-url', default='http://127.0.0.1:9749')
    parser.add_argument('--port', type=int, default=9750)
    parser.add_argument('--page', type=Path)
    args = parser.parse_args()
    page = args.page or Path(__file__).with_name('index.html')
    if not page.exists():
        page = Path(__file__).resolve().parent.parent / 'project-graph.html'
    client = IndexClient(args.cbm_url, args.project, args.source_root)
    server = GraphServer(('127.0.0.1', args.port), page, GraphCache(client))
    print(f'Graph viewer ready at http://127.0.0.1:{args.port}/index.html', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
