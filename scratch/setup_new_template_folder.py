import os
import shutil
from pathlib import Path

base = Path("C:/Users/User/Desktop/Golfy")
templates_dir = base / "templates"
template_old_dir = base / "template_old"
new_template_dir = base / "template"

# 1. Rename templates to template_old
if templates_dir.exists() and not template_old_dir.exists():
    shutil.move(str(templates_dir), str(template_old_dir))
    print("Moved templates -> template_old")
elif templates_dir.exists() and template_old_dir.exists():
    print("template_old already exists")

# 2. Create new template directory
new_template_dir.mkdir(parents=True, exist_ok=True)
print(f"Created {new_template_dir}")

# 3. Create subdirectories in template
for sub in ["admin", "auth", "errors", "music", "playlists", "subscription"]:
    (new_template_dir / sub).mkdir(parents=True, exist_ok=True)
print("Created subdirectories in template")
