"""Offline checks. Run with /usr/bin/python3 -B -m unittest discover -s tests."""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import build
import sources


class LocalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.game = self.root / 'English Game 测试'
        self.game.mkdir()
        for name in build.REQUIRED:
            (self.game / name).write_bytes(b'G' * 2048)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS validation')
    def test_refuses_existing_output_and_game_subdirs(self):
        dst = self.root / 'existing'
        dst.mkdir()
        sentinel = dst / 'keep'
        sentinel.write_bytes(b'x')
        for path in (self.game, self.game / 'new', dst, build.ROOT / 'new-destination'):
            with self.assertRaises(ValueError):
                build.validate(self.game, path)
        self.assertEqual(sentinel.read_bytes(), b'x')
        build.validate(self.game, self.root / '结果')

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS validation')
    def test_missing_dat(self):
        (self.game / 'patch000.dat').unlink()
        with self.assertRaisesRegex(ValueError, 'patch000.dat'):
            build.validate(self.game, self.root / 'new')

    def test_copies_only_game_data(self):
        for name in ['data/SAVEGAME/SLOT01/SAVE.DAT', 'data/maps/area.SAV', 'fallout2.cfg',
                     'data/scripts/custom.int', 'sound/music/note.txt', 'sound/music/world.acm']:
            file = self.game / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'local')
        dst = self.root / 'output'
        build.game_files(self.game, dst)
        self.assertFalse(any((dst / 'data/SAVEGAME').iterdir()))
        self.assertFalse(any((dst / 'data/maps').iterdir()))
        self.assertFalse((dst / 'data/scripts').exists())
        self.assertTrue((dst / 'sound/music/world.acm').is_file())
        self.assertFalse((dst / 'sound/music/note.txt').exists())
        self.assertNotIn(b'local', (dst / 'fallout2.cfg').read_bytes())
        self.assertEqual((self.game / 'fallout2.cfg').read_bytes(), b'local')
        self.assertIn('WINDOWED=0', (dst / 'f2_res.ini').read_text())

    def test_offline_refuses_missing_dependencies(self):
        with self.assertRaises(ValueError):
            sources.obtain(sources.CE, self.root, self.root, True)

    def test_rejects_corrupt_dependency(self):
        (self.game / sources.SDL).write_bytes(b'not the requested disk image')
        with self.assertRaises(ValueError):
            sources.obtain(sources.SDL, self.game, self.root, True)

    def test_rejects_unverified_sdl_folder(self):
        expanded = self.root / 'SDL2'
        expanded.mkdir()
        (expanded / 'License.txt').write_bytes(b'invalid')
        (expanded / 'SDL2.framework').mkdir()
        with self.assertRaisesRegex(ValueError, 'SDL2 未通过校验'):
            with sources.sdl_volume(self.root / sources.SDL, self.root, self.root):
                self.fail('Unverified SDL2 was accepted')

    def test_archive_boundaries(self):
        file = self.root / 'dep.zip'
        def zip_data(prefix, data):
            with zipfile.ZipFile(file, 'w') as z:
                z.writestr(prefix + '/hello.txt', data)
            return sources.zip_digest(file)
        a = zip_data('main', 'same')
        self.assertEqual(a, zip_data('rev', 'same'))
        self.assertNotEqual(a, zip_data('main', 'changed'))
        with self.assertRaises(ValueError):
            zip_data('dir/..', 'bad')


if __name__ == '__main__':
    unittest.main()
