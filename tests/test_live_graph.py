import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from graph_data import assemble_graph
from server import GraphCache, GraphServer, IndexUnavailable


class FakeIndex:
    def __init__(self):
        self.version = 'first'
        self.exports = 0
        self.fail = False
        self.change_during_export = False

    def status(self):
        return {'version': self.version}

    def export(self):
        self.exports += 1
        if self.fail:
            raise IndexUnavailable('Reindexing')
        graph = {'nodes': [], 'edges': [], 'indexedAt': self.version}
        if self.change_during_export:
            self.version = 'second'
            self.change_during_export = False
        return graph


class LiveGraphTests(unittest.TestCase):
    def test_refreshes_only_after_a_new_index_version(self):
        client = FakeIndex()
        cache = GraphCache(client)
        first = cache.get()
        self.assertEqual(cache.get(), first)
        self.assertEqual(client.exports, 1)
        client.version = 'second'
        self.assertEqual(json.loads(cache.get())['version'], 'second')
        self.assertEqual(client.exports, 2)

    def test_does_not_publish_an_export_spanning_two_generations(self):
        client = FakeIndex()
        client.change_during_export = True
        snapshot = json.loads(GraphCache(client).get())
        self.assertEqual(snapshot['indexedAt'], 'second')
        self.assertEqual(client.exports, 2)

    def test_failed_refresh_preserves_the_last_successful_cache(self):
        client = FakeIndex()
        cache = GraphCache(client)
        previous = cache.get()
        client.version = 'second'
        client.fail = True
        with self.assertRaises(IndexUnavailable):
            cache.get()
        self.assertEqual(cache.payload, previous)
        client.fail = False
        self.assertEqual(json.loads(cache.get())['version'], 'second')

    def test_imports_and_definitions_follow_the_supplied_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'app.py').write_text('import json\nfrom helper import run\n', encoding='utf-8')
            (root / 'helper.py').write_text('def run():\n    return 1\n', encoding='utf-8')
            raw = {
                'project': 'sample', 'root': directory, 'metadata': {'generation': 'one'}, 'coverage': [],
                'nodes': [
                    ['1', '["File"]', 'app.py', 'sample.app.file', 'app.py', '0', '0', '', ''],
                    ['2', '["File"]', 'helper.py', 'sample.helper.file', 'helper.py', '0', '0', '', ''],
                    ['3', '["Function"]', 'run', 'sample.helper.run', 'helper.py', '1', '2', 'true', 'false'],
                ], 'edges': [],
            }
            graph = assemble_graph(raw, root)
            self.assertTrue(any(n['name'] == 'run' and n['entry'] for n in graph['nodes']))
            self.assertTrue(any(e['source'] == 'file:app.py' and e['target'] == 'file:helper.py' for e in graph['edges']))
            self.assertTrue(any(n['name'] == 'json' and n['group'] == 'stdlib' for n in graph['nodes']))

    def test_serves_file_origin_and_rejects_unrelated_websites(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / 'index.html'
            page.write_text('<title>Graph</title>', encoding='utf-8')
            server = GraphServer(('127.0.0.1', 0), page, GraphCache(FakeIndex()))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f'http://127.0.0.1:{server.server_port}'
                with urlopen(Request(base + '/api/graph', headers={'Origin': 'null'})) as response:
                    self.assertEqual(response.headers['Access-Control-Allow-Origin'], 'null')
                    self.assertEqual(json.load(response)['version'], 'first')
                with self.assertRaises(HTTPError) as caught:
                    urlopen(Request(base + '/api/graph', headers={'Origin': 'https://example.com'}))
                self.assertEqual(caught.exception.code, 403)
                with self.assertRaises(HTTPError) as caught:
                    urlopen(base + '/../../server.py')
                self.assertEqual(caught.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == '__main__':
    unittest.main()
