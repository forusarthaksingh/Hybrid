import os
import re
from pathlib import Path

src_base = Path("template_old")
dst_base = Path("template")

# List of files already custom created:
already_created = {
    Path("base.html"),
    Path("music/home.html"),
    Path("music/youtube_search.html"),
    Path("music/songs.html"),
    Path("playlists/playlist.html"),
    Path("playlists/playlists.html")
}

font_replacement = """    <!-- Google Fonts: Inter & Plus Jakarta Sans -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">"""

copied = []
for p in src_base.rglob("*.html"):
    rel = p.relative_to(src_base)
    if rel in already_created:
        continue
    
    target = dst_base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    
    with open(p, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Update fonts if standalone HTML
    content = re.sub(
        r'<!-- Google Fonts: Outfit -->.*?<link href="https://fonts.googleapis.com/css2\?family=Outfit:wght@[^"]*" rel="stylesheet">',
        font_replacement,
        content,
        flags=re.DOTALL
    )
    
    with open(target, "w", encoding="utf-8") as f:
        f.write(content)
    copied.append(str(rel))

print(f"Copied and modernized {len(copied)} template files into template/:")
for c in copied:
    print(f" - {c}")
