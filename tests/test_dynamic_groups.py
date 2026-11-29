import tempfile
import unittest
from pathlib import Path

from graph_data import assemble_graph


def file_row(identity, path):
    return [identity, '["File"]', Path(path).name, 'sample.' + identity, path, '0', '0', 'false', 'false']


def raw_graph(root, rows, edges=None):
    return dict(project='sample', root=str(root), metadata={'generation': 'one'},
                coverage=[], nodes=rows, edges=edges or [])


def write(root, path, text=''):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8')


class DynamicGroupTests(unittest.TestCase):
    def test_renamed_and_moved_graph_modules_replace_their_old_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old_path = 'pipeline/original_stage.py'
            write(root, old_path)
            rows = [file_row('old', old_path)]
            before = assemble_graph(raw_graph(root, rows), root)
            old_group = before['groups'][0]['id']
            new_path = 'features/photogrammetry/reconstruct.py'
            (root / new_path).parent.mkdir(parents=True)
            (root / old_path).rename(root / new_path)
            rows.append(file_row('moved', new_path))
            moved = assemble_graph(raw_graph(root, rows), root)
            self.assertEqual([group['name'] for group in moved['groups']], ['features / photogrammetry'])
            self.assertNotIn(old_group, {group['id'] for group in moved['groups']})
            self.assertEqual({node['path'] for node in moved['nodes']}, {new_path})

    def test_splits_application_modules_and_only_emits_populated_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = ['generate.py', 'pipeline/config.py', 'pipeline/image_prep.py', 'pipeline/unity.py']
            for path in paths:
                write(root, path)
            graph = assemble_graph(raw_graph(root, [file_row(str(i), path) for i, path in enumerate(paths)]), root)
            self.assertEqual(len(graph['groups']), len(paths))
            self.assertEqual({group['name'] for group in graph['groups']},
                             {'generate', 'pipeline / config', 'pipeline / image_prep', 'pipeline / unity'})
            self.assertEqual({group['id'] for group in graph['groups']}, {node['group'] for node in graph['nodes']})
            self.assertFalse(any(group['name'] == 'Application' for group in graph['groups']))

    def test_deleted_source_and_its_orphan_dependency_disappear_even_from_an_older_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, 'app.py')
            write(root, 'retired_engine/worker.py')
            write(root, 'THIRD_PARTY_NOTICES.md', '- `retired_engine/` contains an external runtime.\n')
            rows = [file_row('app', 'app.py'), file_row('old', 'retired_engine/worker.py'),
                    ['library', '["Package"]', 'retired-library', 'retired-library', '', '0', '0', '', '']]
            raw = raw_graph(root, rows, [['old', 'library', 'IMPORTS', '1', '1', 'import']])
            before = assemble_graph(raw, root)
            self.assertTrue(any(group['name'] == 'retired_engine' for group in before['groups']))
            (root / 'retired_engine/worker.py').unlink()
            after = assemble_graph(raw, root)
            self.assertEqual([group['name'] for group in after['groups']], ['app'])
            self.assertFalse(any(node['name'] == 'retired-library' for node in after['nodes']))
            self.assertEqual(after['edges'], [])

    def test_new_modules_get_groups_automatically_without_renaming_existing_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, 'pipeline/client.py')
            rows = [file_row('client', 'pipeline/client.py')]
            before = assemble_graph(raw_graph(root, rows), root)
            write(root, 'pipeline/new_stage/prepare.py')
            rows.append(file_row('new', 'pipeline/new_stage/prepare.py'))
            after = assemble_graph(raw_graph(root, rows), root)
            original = next(group for group in after['groups'] if group['id'] == before['groups'][0]['id'])
            self.assertEqual(original, before['groups'][0])
            self.assertTrue(any(group['name'] == 'pipeline / new_stage' for group in after['groups']))

    def test_vendor_paths_and_current_notices_identify_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = ['model_runtime/pipeline.py', 'voxel/third_party/math_lib/include/math.h', 'pipeline/client.py']
            for path in paths:
                write(root, path)
            write(root, 'THIRD_PARTY_NOTICES.md', '- `model_runtime/` is imported runtime source.\n')
            graph = assemble_graph(raw_graph(root, [file_row(str(i), path) for i, path in enumerate(paths)]), root)
            categories = {group['name']: group['category'] for group in graph['groups']}
            self.assertEqual(categories['model_runtime'], 'dependency')
            self.assertEqual(categories['math_lib'], 'dependency')
            self.assertEqual(categories['pipeline / client'], 'project')

    def test_resolves_imports_into_a_vendored_distribution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, 'worker.py', 'import voxel_core\n')
            write(root, 'voxel_dist/voxel_core/__init__.py')
            write(root, 'THIRD_PARTY_NOTICES.md', '- `voxel_dist/` contains a dependency.\n')
            rows = [file_row('worker', 'worker.py'), file_row('voxel', 'voxel_dist/voxel_core/__init__.py')]
            graph = assemble_graph(raw_graph(root, rows), root)
            self.assertTrue(any(edge['source'] == 'file:worker.py' and
                                edge['target'] == 'file:voxel_dist/voxel_core/__init__.py' for edge in graph['edges']))
            self.assertFalse(any(node['id'] == 'import:voxel_core' for node in graph['nodes']))
