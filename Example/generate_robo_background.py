"""Create a 1920 × 1080 ROBO background for the Playoff projector view.

Example:
    py generate_robo_background.py 2027
    py generate_robo_background.py 2028 --output robo_2028.png
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


CANVAS_SIZE = (1920, 1080)
TEMPLATE_NAME = "logo robo 1920x1080.jpg"
DEFAULT_FONT = Path(r"C:\Windows\Fonts\bahnschrift.ttf")
ROBO_ORANGE = "#ff9214"
LOWER_LOGO_CROP = (1130, 245, 1730, 815)
LOWER_LOGO_BOX = (1125, 770, 1395, 1027)


def _resample_lanczos() -> int:
    """Return the Pillow LANCZOS value on both old and current Pillow releases."""
    try:
        return Image.Resampling.LANCZOS
    except AttributeError:
        return Image.LANCZOS


def _load_font(size: int, font_path: Path | None = None) -> ImageFont.FreeTypeFont:
    """Load the technical font used for the editable competition year."""
    selected = font_path or DEFAULT_FONT
    if not selected.is_file():
        raise FileNotFoundError(f"Nenalezen font pro rok: {selected}. Použijte parametr --font.")
    return ImageFont.truetype(str(selected), size=size)


def _draw_cable(draw: ImageDraw.ImageDraw, *, offset_x: int, offset_y: int) -> None:
    """Draw the thin decorative cable continuing through the lower year."""
    points = []
    start = (offset_x + 40, offset_y + 181)
    control_a = (offset_x + 145, offset_y + 247)
    control_b = (offset_x + 225, offset_y + 174)
    end = (offset_x + 350, offset_y + 220)
    for step in range(41):
        t = step / 40
        inverse = 1 - t
        x = inverse**3 * start[0] + 3 * inverse**2 * t * control_a[0] + 3 * inverse * t**2 * control_b[0] + t**3 * end[0]
        y = inverse**3 * start[1] + 3 * inverse**2 * t * control_a[1] + 3 * inverse * t**2 * control_b[1] + t**3 * end[1]
        points.append((round(x), round(y)))
    draw.line(points, fill="#ca651f", width=2)


def generate_background(year: int, output: Path, *, template: Path | None = None, font_path: Path | None = None) -> Path:
    """Generate a Playoff-sized PNG with the upper and lower ROBO marks."""
    if not 2000 <= year <= 2099:
        raise ValueError("Rok musí být celé číslo v rozsahu 2000 až 2099.")

    template_path = template or Path(__file__).with_name(TEMPLATE_NAME)
    if not template_path.is_file():
        raise FileNotFoundError(f"Nenalezena předloha pozadí: {template_path}")

    with Image.open(template_path) as source:
        background = source.convert("RGB").resize(CANVAS_SIZE, _resample_lanczos())
        lower_logo = source.convert("RGBA").crop(LOWER_LOGO_CROP)

    lower_logo.thumbnail((LOWER_LOGO_BOX[2] - LOWER_LOGO_BOX[0], LOWER_LOGO_BOX[3] - LOWER_LOGO_BOX[1]), _resample_lanczos())
    lower_x = LOWER_LOGO_BOX[0] + ((LOWER_LOGO_BOX[2] - LOWER_LOGO_BOX[0]) - lower_logo.width) // 2
    lower_y = LOWER_LOGO_BOX[1]
    background.paste(lower_logo, (lower_x, lower_y), lower_logo)

    draw = ImageDraw.Draw(background)
    year_font = _load_font(66, font_path)
    year_text = str(year)
    bbox = draw.textbbox((0, 0), year_text, font=year_font)
    year_x = lower_x + (lower_logo.width - (bbox[2] - bbox[0])) // 2
    draw.text((year_x, 1000), year_text, font=year_font, fill=ROBO_ORANGE)
    _draw_cable(draw, offset_x=lower_x - 35, offset_y=lower_y + 35)

    output.parent.mkdir(parents=True, exist_ok=True)
    background.save(output, "PNG", optimize=True)
    return output


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Vytvoří pozadí ROBO 1920 × 1080 px pro Playoff.")
    parser.add_argument("year", type=int, help="Rok soutěže, například 2027")
    parser.add_argument("--output", type=Path, help="Cesta výsledného PNG; výchozí je robo_<rok>_playoff_1920x1080.png.")
    parser.add_argument("--template", type=Path, help="Volitelná vlastní předloha 1920 × 1080 s horním logem ROBO.")
    parser.add_argument("--font", type=Path, help="Volitelný font pro rok; výchozí je Windows Bahnschrift.")
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    output = arguments.output or Path.cwd() / f"robo_{arguments.year}_playoff_1920x1080.png"
    result = generate_background(arguments.year, output, template=arguments.template, font_path=arguments.font)
    print(f"Vytvořeno: {result.resolve()}")


if __name__ == "__main__":
    main()
