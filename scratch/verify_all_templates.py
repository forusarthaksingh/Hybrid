import os
import sys
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))
os.chdir(str(root_dir))

try:
    from app import create_app
    app = create_app()
    print(f"Flask App initialized. Template folder: {app.template_folder}")
    
    env = app.jinja_env
    template_dir = Path(app.template_folder)
    
    count = 0
    errors = 0
    for p in template_dir.rglob("*.html"):
        rel_name = p.relative_to(template_dir).as_posix()
        try:
            tmpl = env.get_template(rel_name)
            count += 1
            print(f"  [OK] {rel_name}")
        except Exception as e:
            errors += 1
            print(f"  [FAIL] {rel_name}: {e}")
            
    print(f"\nVerification finished: {count} passed, {errors} errors.")
    if errors > 0:
        sys.exit(1)
except Exception as exc:
    print(f"Error testing templates: {exc}")
    sys.exit(1)
