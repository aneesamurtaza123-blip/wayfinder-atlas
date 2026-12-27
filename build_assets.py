"""Fetches or creates the larger files when the online version is built (Docker).
Locally these files already exist and nothing happens."""
import subprocess
import urllib.request
from pathlib import Path

S = Path(__file__).parent / "static"
DL = {
    S / "chart.umd.min.js": "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js",
    S / "fonts/CrimsonText-Bold.ttf": "https://github.com/google/fonts/raw/main/ofl/crimsontext/CrimsonText-Bold.ttf",
    S / "fonts/CrimsonText-SemiBoldItalic.ttf": "https://github.com/google/fonts/raw/main/ofl/crimsontext/CrimsonText-SemiBoldItalic.ttf",
}
for target, url in DL.items():
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(url, target)
            print("downloaded", target.name)
        except Exception as e:  # noqa: BLE001
            print("could not download", url, e)

# make the fonts known to the system so the share image uses them
fontdir = Path("/usr/local/share/fonts/wayfinder")
try:
    fontdir.mkdir(parents=True, exist_ok=True)
    for f in (S / "fonts").glob("*.ttf"):
        (fontdir / f.name).write_bytes(f.read_bytes())
    subprocess.run(["fc-cache", "-f"], check=False)
except Exception:  # noqa: BLE001
    pass

try:
    import cairosvg
except ImportError:
    cairosvg = None
logo = (S / "img/logo.svg").read_text()
inner = logo.split(">", 1)[1].rsplit("</svg>", 1)[0]
if cairosvg and not (S / "img/logo-512.png").exists():
    cairosvg.svg2png(bytestring=logo.encode(), write_to=str(S / "img/logo-512.png"), output_width=512, output_height=512)
if cairosvg and not (S / "img/og-image.png").exists():
    og = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630"><defs><linearGradient id="b" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1B3354"/><stop offset="1" stop-color="#0F6E66"/></linearGradient></defs>
<rect width="1200" height="630" fill="url(#b)"/><g transform="translate(70,215) scale(3.1)">{inner}</g>
<g transform="translate(305,240) scale(1.38)">
<text x="0" y="62" font-family="Crimson Text" font-size="76" font-weight="700" fill="#FFFFFF">Wayfinder</text>
<text x="392" y="62" font-family="Crimson Text" font-size="76" font-style="italic" font-weight="600" fill="#7FE0D3">Atlas</text>
<path d="M388 82 C 432 73, 492 73, 550 79" fill="none" stroke="#F2A93B" stroke-width="4" stroke-linecap="round"/><circle cx="560" cy="80" r="3.6" fill="#F2A93B"/>
<text x="3" y="114" font-family="DejaVu Sans" font-size="15" letter-spacing="6.2" fill="#BFE9E3">CROSS-CULTURAL NAVIGATION ANALYZER</text></g>
<text x="309" y="470" font-family="DejaVu Sans" font-size="24" fill="#F2A93B">Menus · Search · Headlines · Page length · Trust cues</text></svg>'''
    cairosvg.svg2png(bytestring=og.encode(), write_to=str(S / "img/og-image.png"))
print("assets ready")
