import importlib.util
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops


MODULE_PATH = Path(__file__).with_name("generate_robo_background.py")
SPECIFICATION = importlib.util.spec_from_file_location("generate_robo_background", MODULE_PATH)
generator = importlib.util.module_from_spec(SPECIFICATION)
SPECIFICATION.loader.exec_module(generator)


class GenerateRoboBackgroundTests(unittest.TestCase):
    def test_generates_playoff_sized_png_for_requested_year(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robo_2027.png"
            result = generator.generate_background(2027, output)

            self.assertEqual(result, output)
            with Image.open(output) as image:
                self.assertEqual(image.size, (1920, 1080))
                self.assertEqual(image.mode, "RGB")
                lower_area = image.crop((1125, 770, 1395, 1080))
                solid_background = Image.new("RGB", lower_area.size, image.getpixel((0, 0)))
                self.assertIsNotNone(ImageChops.difference(lower_area, solid_background).getbbox())

    def test_rejects_year_outside_supported_range(self):
        with self.assertRaisesRegex(ValueError, "2000 až 2099"):
            generator.generate_background(1999, Path("ignored.png"))


if __name__ == "__main__":
    unittest.main()
