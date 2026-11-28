import copy
import json
import tempfile
import unittest
from pathlib import Path

from refresh_graph import DATA_SCRIPT, save_snapshot


def graph(generation='old'):
    return {'project': 'sample', 'indexedAt': generation,
            'nodes': [{'id': 'module', 'name': '</script> module'}],
            'edges': [], 'groups': []}


class SnapshotPublicationTests(unittest.TestCase):
    def make_page(self, folder):
        page = Path(folder) / 'index.html'
        page.write_text('<title>Keep this viewer</title>\n<script id="graph-data" type="application/json">'
                        + json.dumps(graph()).replace('<', '\\u003c')
                        + '</script>\n<script>keepViewer();</script>', encoding='utf-8')
        return page

    def test_updates_embedded_data_and_preserves_the_existing_viewer(self):
        with tempfile.TemporaryDirectory() as folder:
            page = self.make_page(folder)
            self.assertTrue(save_snapshot(page, graph('new')))
            text = page.read_text(encoding='utf-8')
            self.assertTrue(text.startswith('<title>Keep this viewer</title>'))
            self.assertTrue(text.endswith('<script>keepViewer();</script>'))
            self.assertEqual(json.loads(DATA_SCRIPT.search(text).group(2))['indexedAt'], 'new')
            self.assertIn('\\u003c/script>', text)

    def test_connection_changes_and_row_order_do_not_create_a_new_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            page = self.make_page(folder)
            current = graph('new')
            current['nodes'].append({'id': 'second', 'name': 'other'})
            current['edges'] = [{'source': 'module', 'target': 'second', 'type': 'IMPORTS'},
                                {'source': 'second', 'target': 'module', 'type': 'CALLS'}]
            save_snapshot(page, current)
            before = page.read_bytes()
            shuffled = copy.deepcopy(current)
            shuffled['nodes'].reverse()
            shuffled['edges'].reverse()
            shuffled['version'] = 'a new connection stamp'
            shuffled['live'] = {'watcherRunning': True}
            self.assertFalse(save_snapshot(page, shuffled))
            self.assertEqual(page.read_bytes(), before)

    def test_missing_endpoint_preserves_the_last_saved_page(self):
        with tempfile.TemporaryDirectory() as folder:
            page = self.make_page(folder)
            before = page.read_bytes()
            invalid = graph('new')
            invalid['edges'] = [{'source': 'module', 'target': 'missing'}]
            with self.assertRaisesRegex(ValueError, 'missing endpoints'):
                save_snapshot(page, invalid)
            self.assertEqual(page.read_bytes(), before)

    def test_rejects_a_page_without_the_expected_data_script(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / 'index.html'
            page.write_text('<title>Other page</title>', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'graph-data'):
                save_snapshot(page, graph('new'))
            self.assertEqual(page.read_text(encoding='utf-8'), '<title>Other page</title>')


if __name__ == '__main__':
    unittest.main()
