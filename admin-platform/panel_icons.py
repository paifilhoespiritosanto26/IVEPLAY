"""Build role-specific icons from original approved logos without changing originals."""
from pathlib import Path
from PIL import Image, ImageOps

def build_icons():
    root=Path(__file__).resolve().parent / "static"
    output=root / "icons"
    output.mkdir(exist_ok=True)
    for role,logo in {"super_admin":"chef-fundador.png","chef_master":"super-admin.png","ultra_master":"ultra-master.png","master_revenda":"master-revenda.png"}.items():
        with Image.open(root / "logos" / logo) as source:
            image=source.convert("RGBA")
            if role == "super_admin":
                bounds = image.getbbox()
                if bounds:
                    image = image.crop(bounds)
            for size in (192,512):
                scale = .98 if role == "super_admin" else .9
                art=ImageOps.contain(image,(int(size*scale),int(size*scale)),Image.Resampling.LANCZOS)
                canvas=Image.new("RGBA",(size,size),(0,0,0,255))
                canvas.alpha_composite(art,((size-art.width)//2,(size-art.height)//2))
                canvas.convert("RGB").save(output / f"{role}-{size}.png",format="PNG",optimize=True)
if __name__=="__main__":
    build_icons()
