"""Draws icon.ico: the gold 死 ("death") on a dark ember plate. Needs Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
N = 1024  # draw big, then scale down for each icon size

GOLD = (242, 193, 78)
GOLD_DIM = (201, 164, 92)
EMBER = (224, 69, 43)


def font(size):
    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


img = Image.new("RGBA", (N, N), (0, 0, 0, 0))

# plate: rounded square with a warm radial gradient
plate = Image.new("RGBA", (N, N), (0, 0, 0, 0))
grad = Image.radial_gradient("L").resize((N, N))
dark = Image.new("RGBA", (N, N), (14, 9, 7, 255))
warm = Image.new("RGBA", (N, N), (58, 28, 14, 255))
plate = Image.composite(dark, warm, grad)
mask = Image.new("L", (N, N), 0)
ImageDraw.Draw(mask).rounded_rectangle((24, 24, N - 24, N - 24), radius=200, fill=255)
img.paste(plate, (0, 0), mask)

d = ImageDraw.Draw(img)
d.rounded_rectangle((60, 60, N - 60, N - 60), radius=165, outline=GOLD_DIM, width=22)

# ember glow behind the glyph
glyph_font = font(640)
glow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
ImageDraw.Draw(glow).text((N / 2, N / 2 + 10), "死", font=glyph_font, fill=EMBER + (255,), anchor="mm")
glow = glow.filter(ImageFilter.GaussianBlur(40))
img.alpha_composite(glow)

# glyph with dark outline
d = ImageDraw.Draw(img)
d.text((N / 2, N / 2 + 10), "死", font=glyph_font, fill=GOLD, anchor="mm",
       stroke_width=18, stroke_fill=(11, 8, 6))

img.save(HERE / "icon.png")
img.save(HERE / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", HERE / "icon.ico")
