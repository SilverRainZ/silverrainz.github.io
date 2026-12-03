import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).parents[1] / 'scripts' / 'compare_images.py'
SPEC = importlib.util.spec_from_file_location('compare_images', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def temporary_directory():
    cache = Path.home() / '.cache' / 'agents' / 'image-score-skill-tests'
    cache.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=cache)


class CompareImagesTests(unittest.TestCase):
    def test_invalid_note_heights(self):
        image = Image.new('RGB', (10, 10))
        for height in [0, -1, float('nan'), float('inf')]:
            with self.subTest(height=height), self.assertRaises(ValueError):
                module.compose(image, image, height, 10, 10)

    def test_equal_note_sizes_not_equal_page_heights(self):
        left = Image.new('RGB', (100, 800), 'black')
        right = Image.new('RGB', (300, 600), 'black')
        image, scales = module.compose(left, right, 10, 30, 30)
        self.assertEqual(scales, (3, 1))
        self.assertEqual(image.width, 300 + 300 + 96)
        self.assertGreater(image.height, 2400)

    def test_row_anchors_align_baselines(self):
        left = Image.new('RGB', (10, 20), 'white')
        right = Image.new('RGB', (10, 30), 'white')
        left.putpixel((5, 10), (255, 0, 0))
        right.putpixel((5, 20), (0, 0, 255))
        rows = [{'left': [0, 0, 10, 20], 'right': [0, 0, 10, 30],
                 'left_anchor': 10, 'right_anchor': 20}]
        image, _ = module.compose(left, right, 10, 10, 10, rows)
        self.assertEqual(image.getpixel((24 + 5, 72 + 24 + 20)), (255, 0, 0))
        self.assertEqual(image.getpixel((24 + 10 + 48 + 5, 72 + 24 + 20)), (0, 0, 255))

    def test_invalid_rectangles_are_not_silently_padded(self):
        image = Image.new('RGB', (10, 10))
        for rect in [[0, 0, 11, 10], [-1, 0, 4, 4], [0, 0, 0, 4],
                     [0, 0, 1.5, 4], [True, 0, 4, 4], [0, 0, 1]]:
            with self.subTest(rect=rect), self.assertRaises(ValueError):
                module.rectangle(image, rect)

    def test_invalid_anchor(self):
        image = Image.new('RGB', (10, 10))
        for anchor in [-1, 11, float('nan'), '5', True]:
            rows = [{'left': [0, 0, 10, 10], 'right': [0, 0, 10, 10],
                     'left_anchor': anchor}]
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                module.compose(image, image, 10, 10, 10, rows)

    def test_empty_rows_are_rejected(self):
        image = Image.new('RGB', (10, 10))
        with self.assertRaises(ValueError):
            module.compose(image, image, 10, 10, 10, [])

    def test_transparency_has_white_background(self):
        with temporary_directory() as directory:
            path = Path(directory) / 'transparent.png'
            Image.new('RGBA', (5, 5), (0, 0, 0, 0)).save(path)
            self.assertEqual(module.white_image(path).getpixel((2, 2)), (255, 255, 255))

    def test_exif_orientation_is_applied_before_cropping(self):
        with temporary_directory() as directory:
            path = Path(directory) / 'rotated.jpg'
            image = Image.new('RGB', (3, 5), 'white')
            exif = image.getexif()
            exif[274] = 6
            image.save(path, exif=exif)
            self.assertEqual(module.white_image(path).size, (5, 3))

    def test_cli_writes_png_and_reports_scale(self):
        with temporary_directory() as directory:
            directory = Path(directory)
            left, right = directory / 'left.png', directory / 'right.png'
            output = directory / 'out.png'
            Image.new('RGB', (20, 30), 'white').save(left)
            Image.new('RGB', (20, 30), 'white').save(right)
            run = subprocess.run([sys.executable, str(SCRIPT), str(left), str(right), str(output),
                                  '--left-note-height', '10', '--right-note-height', '20'],
                                 check=False, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            report = json.loads(run.stdout)
            self.assertEqual((report['left_scale'], report['right_scale']), (4, 2))
            self.assertTrue(output.is_file())

    def test_cli_rejects_overwriting_source(self):
        with temporary_directory() as directory:
            path = Path(directory) / 'source.png'
            Image.new('RGB', (5, 5), 'white').save(path)
            run = subprocess.run([sys.executable, str(SCRIPT), str(path), str(path), str(path),
                                  '--left-note-height', '10', '--right-note-height', '10'],
                                 check=False, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn('overwrite', run.stderr)


if __name__ == '__main__':
    unittest.main()
