#!/usr/bin/env python3
"""Turn the generated artwork into 450x450 watch face assets.

For each face this writes:
  <out_dir>/drawable/bg.png      - the art, darkened at the bottom so text stays readable
  <out_dir>/drawable/preview.png - a mock-up used by the watch face picker
  <art_dir>/preview.png          - the same mock-up, kept next to the source art
"""
import os
import sys
from glob import glob

from PIL import Image, ImageDraw, ImageFilter, ImageFont, UnidentifiedImageError

SIZE = 450


def find_font(bold):
    """Prefer a font handed to us by build.sh, then anything installed system-wide."""
    wanted = ["Roboto-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold \
        else ["Roboto-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    candidates = []
    font_dir = os.environ.get("WATCHFACE_FONT_DIR")
    search_roots = [r for r in (font_dir,) if r] + [
        "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts")]
    for root in search_roots:
        for pattern in ("*.ttf", "**/*.ttf", "**/*.otf"):
            candidates.extend(glob(os.path.join(root, pattern), recursive=True))
    by_name = {os.path.basename(p): p for p in candidates}
    for name in wanted:
        if name in by_name:
            return by_name[name]

    # Looser match: any bold-ish / regular-ish face we can find.
    for path in candidates:
        low = os.path.basename(path).lower()
        if bold and "bold" in low:
            return path
        if not bold and ("regular" in low or "medium" in low):
            return path
    return None


def load_image(path):
    """Open an image, or stop with a readable message instead of a traceback."""
    try:
        with Image.open(path) as im:
            im.load()
            return im.convert("RGB")
    except UnidentifiedImageError:
        sys.exit(f"ERROR: not a readable image: {path}")
    except (OSError, ValueError) as exc:
        sys.exit(f"ERROR: could not read image {path}: {exc}")


def square_cover(img, size=SIZE):
    w, h = img.size
    side = min(w, h)
    img = img.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    return img.resize((size, size), Image.LANCZOS)


def build_bg(src_path):
    art = square_cover(load_image(src_path))
    art = art.filter(ImageFilter.GaussianBlur(0.4))

    # Vertical gradient: clear at the top, near-black behind the time.
    fade = Image.new("L", (1, SIZE))
    for y in range(SIZE):
        if y < 170:
            v = 0
        else:
            t = (y - 170) / (SIZE - 170)
            v = int(205 * (t ** 1.35))
        fade.putpixel((0, y), v)
    fade = fade.resize((SIZE, SIZE))
    return Image.composite(Image.new("RGB", (SIZE, SIZE), (0, 0, 0)), art, fade)


def accent_rgb(accent):
    """#AARRGGBB (as used in the watch face XML) or #RRGGBB -> (r, g, b).

    build.sh rejects a malformed colour before we are called; this only has to
    fail readably if the script is run by hand.
    """
    digits = accent.lstrip("#")
    if len(digits) not in (6, 8):
        sys.exit(f"ERROR: bad accent colour '{accent}' (expected #RRGGBB or #AARRGGBB)")
    try:
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        sys.exit(f"ERROR: bad accent colour '{accent}' (expected #RRGGBB or #AARRGGBB)")


def build_preview(bg, accent):
    """Approximation of the rendered face, for the system preview."""
    img = bg.copy()
    d = ImageDraw.Draw(img)

    bold, regular = find_font(True), find_font(False)
    f_time = ImageFont.truetype(bold, 62) if bold else ImageFont.load_default()
    f_date = ImageFont.truetype(regular, 22) if regular else ImageFont.load_default()
    # Bottom row: 20 px, same as app/res/raw/watchface.xml.
    f_small = ImageFont.truetype(regular, 20) if regular else ImageFont.load_default()
    f_ampm = ImageFont.truetype(regular, 15) if regular else ImageFont.load_default()

    # Matches the coordinates in app/res/raw/watchface.xml.
    d.text((SIZE / 2, 278 + 43), "10:08", font=f_time, fill=(255, 255, 255), anchor="mm")
    d.text((312, 308 + 14), "PM", font=f_ampm, fill=(204, 204, 204), anchor="lm")
    d.text((SIZE / 2, 362 + 17), "Mon 8 Dec", font=f_date, fill=accent_rgb(accent), anchor="mm")
    # Steps sit bottom-right (x 226-326, right-aligned). The weather on the left
    # of the same row is only drawn when the watch has weather data, so the
    # preview leaves it out instead of showing a number that cannot exist yet.
    d.text((326, 394 + 16), "8,432 steps", font=f_small, fill=(179, 179, 179), anchor="rm")

    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, SIZE - 1, SIZE - 1), fill=255)
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    out.paste(img, (0, 0), mask)
    return out


def main():
    if len(sys.argv) != 7:
        sys.exit("usage: make_assets.py <source.jpg> <out_res_dir> <accent #RRGGBB> <id> <label> <art_dir>")
    src, out_dir, accent, face_id, _label, art_dir = sys.argv[1:7]
    drawable = os.path.join(out_dir, "drawable")
    os.makedirs(drawable, exist_ok=True)

    bg = build_bg(src)
    bg.save(os.path.join(drawable, "bg.png"), optimize=True)
    preview = build_preview(bg, accent)
    preview.save(os.path.join(drawable, "preview.png"), optimize=True)

    os.makedirs(art_dir, exist_ok=True)
    preview.save(os.path.join(art_dir, f"{face_id}-preview.png"), optimize=True)
    print("    assets written for", os.path.basename(out_dir))


if __name__ == "__main__":
    main()