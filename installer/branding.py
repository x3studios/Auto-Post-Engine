"""Build every Windows icon size from the user's transparent master."""
from PIL import Image, ImageOps
from pathlib import Path

source = Image.open('icon.png').convert('RGBA')
bounds = source.getchannel('A').point(lambda a: 255 if a > 24 else 0).getbbox()
if not bounds:
    raise ValueError("Empty icon")
art = ImageOps.contain(source.crop(bounds), (1016,1016), Image.Resampling.LANCZOS)
logo = Image.new('RGBA',(1024,1024))
logo.alpha_composite(art,((1024-art.width)//2,(1024-art.height)//2))
Path('dist').mkdir(exist_ok=True)
logo.save('dist/icon.png')
sizes = [(n,n) for n in (16,20,24,32,40,48,64,96,128,256)]
logo.save('installer/icon.ico',sizes=sizes)
assert Image.open('installer/icon.ico').ico.sizes() == set(sizes)
assert max(art.size) >= 1000 and logo.getpixel((0,0))[3]==0
