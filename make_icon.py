#!/usr/bin/env python3
"""
make_icon.py -- Generate icon.png and icon.ico for ST Unpacker.

Same family as the other unpackers: a rounded square in the app's own window colour. The
mark is "unpacking": a small packed block in the middle with four arrows bursting out of it
towards the corners, and a bold "ST" with an amber bar underneath.

Run:  python make_icon.py
Output: icon.png (1024x1024) and icon.ico (multi-size) in the current directory.
"""

import io
import math
import struct

from PIL import Image, ImageDraw, ImageFont

SIZE = 1024
SS = 2                                   # draw at 2x and shrink for smooth edges
RADIUS = 200

BG_COLOR = (22, 40, 40, 255)             # deep teal-charcoal, the app window colour
BLOCK_COLOR = (230, 242, 239, 255)       # near-white packed block
ARROW_COLOR = (95, 214, 195, 255)        # mint, the app's accent
BAR_COLOR = (242, 184, 75, 255)          # amber
TEXT_COLOR = (230, 242, 239, 255)


def load_font(size):
    for name in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def arrow(d, cx, cy, ang, start, length, shaft, head_len, head_w, color):
    """An arrow leaving (cx,cy) at angle `ang`: shaft from `start` out to `start+length`."""
    ca, sa = math.cos(ang), math.sin(ang)
    px, py = -sa, ca                                   # perpendicular
    s0 = start
    s1 = start + length - head_len
    tip = start + length
    shaft_poly = [(cx + ca * s0 + px * shaft / 2, cy + sa * s0 + py * shaft / 2),
                  (cx + ca * s1 + px * shaft / 2, cy + sa * s1 + py * shaft / 2),
                  (cx + ca * s1 - px * shaft / 2, cy + sa * s1 - py * shaft / 2),
                  (cx + ca * s0 - px * shaft / 2, cy + sa * s0 - py * shaft / 2)]
    head_poly = [(cx + ca * tip, cy + sa * tip),
                 (cx + ca * s1 + px * head_w / 2, cy + sa * s1 + py * head_w / 2),
                 (cx + ca * s1 - px * head_w / 2, cy + sa * s1 - py * head_w / 2)]
    d.polygon(shaft_poly, fill=color)
    d.polygon(head_poly, fill=color)


def main():
    S = SIZE * SS
    img = Image.new("RGBA", (S, S), BG_COLOR)
    d = ImageDraw.Draw(img)
    cx, cy = S // 2, int(S * 0.44)

    # four arrows bursting out of the middle, towards the corners
    for deg in (45, 135, 225, 315):
        arrow(d, cx, cy, math.radians(deg), start=S * 0.165, length=S * 0.265, shaft=S * 0.075,
              head_len=S * 0.115, head_w=S * 0.20, color=ARROW_COLOR)

    # the packed block
    b = S * 0.095
    d.rounded_rectangle([cx - b, cy - b, cx + b, cy + b], radius=S * 0.03, fill=BLOCK_COLOR)

    # ST + amber bar
    font = load_font(int(S * 0.22))
    bbox = d.textbbox((0, 0), "ST", font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = cx - tw // 2 - bbox[0]
    ty = int(S * 0.735) - bbox[1]
    d.text((tx, ty), "ST", font=font, fill=TEXT_COLOR)
    bar_y = ty + bbox[1] + th + S * 0.035
    d.rounded_rectangle([cx - tw * 0.55, bar_y, cx + tw * 0.55, bar_y + S * 0.022],
                        radius=S * 0.011, fill=BAR_COLOR)

    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=RADIUS, fill=255)
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    out.paste(img, mask=mask)
    out.save("icon.png")
    print("Saved icon.png")
    build_ico("icon.png", "icon.ico")
    print("Saved icon.ico")


def build_ico(png_path, ico_path):
    sizes = [256, 128, 64, 48, 32, 16]
    images = []
    src = Image.open(png_path).convert("RGBA")
    for s in sizes:
        buf = io.BytesIO()
        src.resize((s, s), Image.LANCZOS).save(buf, format="PNG")
        images.append(buf.getvalue())
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + len(images) * 16
    directory = b""
    for i, data in enumerate(images):
        s = sizes[i]
        directory += struct.pack("<BBBBHHII", s if s < 256 else 0, s if s < 256 else 0, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(ico_path, "wb") as f:
        f.write(header + directory)
        for data in images:
            f.write(data)


if __name__ == "__main__":
    main()
