"""Contact sheet of PNGs for quick review. usage: sheet.py out.png cols cellwidth file..."""
import sys
from PIL import Image
out, cols, cw = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
ims = [Image.open(f).convert("RGB") for f in sys.argv[4:]]
ims = [i.resize((cw, round(i.height * cw / i.width))) for i in ims]
ch = max(i.height for i in ims); rows = -(-len(ims) // cols)
sheet = Image.new("RGB", (cols * cw + (cols + 1) * 8, rows * ch + (rows + 1) * 8), "#888")
for k, i in enumerate(ims):
    sheet.paste(i, (8 + (k % cols) * (cw + 8), 8 + (k // cols) * (ch + 8)))
sheet.save(out)
