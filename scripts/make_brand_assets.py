"""Generate the application logo, PWA icons and favicon.

Run with:  python scripts/make_brand_assets.py

The mark is drawn at 4x and downsampled for clean antialiased edges. Outputs
land in ``app/static/img``. Re-run after changing the colour palette or mark.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "app" / "static" / "img"
OUT_DIR.mkdir(parents=True, exist_ok=True)

BG = (16, 20, 18, 255)  # #101412
GREEN = (57, 211, 83, 255)  # #39D353
GREEN_DARK = (35, 134, 54, 255)  # #238636
MUTED = (160, 173, 163, 255)  # #A0ADA3
WHITE = (240, 246, 240, 255)  # #F0F6F0

SS = 4  # supersampling factor


def draw_mark(size: int, *, background: bool = True, rounded: bool = True, padding: float = 0.14) -> Image.Image:
    """Render the shield-and-check mark on a square canvas."""
    canvas_size = size * SS
    image = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    radius = int(canvas_size * 0.22) if rounded else 0
    if background:
        draw.rounded_rectangle(
            [0, 0, canvas_size - 1, canvas_size - 1],
            radius=radius,
            fill=BG,
        )
        inset = max(2, int(canvas_size * 0.012))
        draw.rounded_rectangle(
            [inset, inset, canvas_size - 1 - inset, canvas_size - 1 - inset],
            radius=max(0, radius - inset),
            outline=GREEN_DARK,
            width=max(2, int(canvas_size * 0.012)),
        )

    # Shield geometry within the padded inner square.
    left = int(canvas_size * padding)
    right = canvas_size - left
    top = int(canvas_size * padding)
    bottom = canvas_size - left
    width = right - left
    height = bottom - top

    cx = (left + right) / 2
    shoulder = top + height * 0.52
    tip = bottom - height * 0.02

    shield = [
        (cx, top + height * 0.02),
        (right - width * 0.04, top + height * 0.20),
        (right - width * 0.08, shoulder),
        (cx, tip),
        (left + width * 0.08, shoulder),
        (left + width * 0.04, top + height * 0.20),
    ]
    draw.polygon(shield, fill=GREEN)
    draw.line(shield + [shield[0]], fill=GREEN_DARK, width=max(2, int(canvas_size * 0.012)), joint="curve")

    # Inner dark shield to create a bold green rim.
    inner_inset = width * 0.115
    inner = [
        (cx, top + height * 0.13),
        (right - width * 0.145, top + height * 0.26),
        (right - width * 0.17, shoulder - height * 0.03),
        (cx, tip - height * 0.13),
        (left + width * 0.17, shoulder - height * 0.03),
        (left + width * 0.145, top + height * 0.26),
    ]
    draw.polygon(inner, fill=BG)

    # Check mark.
    check_width = max(3, int(width * 0.11))
    check = [
        (cx - width * 0.20, top + height * 0.47),
        (cx - width * 0.035, top + height * 0.62),
        (cx + width * 0.22, top + height * 0.34),
    ]
    draw.line(check, fill=GREEN, width=check_width, joint="curve")
    # Round the check ends.
    end_r = check_width / 2
    for point in (check[0], check[-1]):
        draw.ellipse(
            [point[0] - end_r, point[1] - end_r, point[0] + end_r, point[1] + end_r],
            fill=GREEN,
        )

    # Small status tick at the shield base.
    dot_r = width * 0.035
    draw.ellipse([cx - dot_r, bottom - height * 0.16 - dot_r, cx + dot_r, bottom - height * 0.16 + dot_r], fill=GREEN_DARK)

    return image.resize((size, size), Image.LANCZOS)


def save_png(image: Image.Image, name: str) -> None:
    path = OUT_DIR / name
    image.save(path, format="PNG", optimize=True)
    print(f"wrote {path.relative_to(BASE_DIR)} ({image.width}x{image.height})")


def main() -> None:
    save_png(draw_mark(512), "logo.png")
    save_png(draw_mark(192), "icon-192.png")
    save_png(draw_mark(512), "icon-512.png")
    save_png(draw_mark(180), "apple-touch-icon.png")
    save_png(draw_mark(512, rounded=False, padding=0.20), "icon-maskable-512.png")

    # Favicon with multiple embedded sizes.
    favicon = draw_mark(64)
    ico_path = OUT_DIR / "favicon.ico"
    favicon.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64)],
    )
    print(f"wrote {ico_path.relative_to(BASE_DIR)}")

    # Simple light-on-dark wordmark used by the login hero if needed.
    wordmark = Image.new("RGBA", (640, 160), (0, 0, 0, 0))
    mark = draw_mark(128, rounded=True)
    wordmark.paste(mark, (8, 16), mark)
    draw = ImageDraw.Draw(wordmark)
    draw.rectangle([0, 0, 0, 0], fill=(0, 0, 0, 0))
    wordmark.save(OUT_DIR / "wordmark.png", format="PNG", optimize=True)
    print(f"wrote {(OUT_DIR / 'wordmark.png').relative_to(BASE_DIR)}")


if __name__ == "__main__":
    main()
