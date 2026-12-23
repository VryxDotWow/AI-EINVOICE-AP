from pathlib import Path
from datetime import datetime
import shutil
import sys

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
APP = BACKEND / "ap_app.py"
MODULE_SOURCE = ROOT / "backend" / "ap_gl_drilldown.py"

if not APP.is_file():
    print(f"STOP: Could not find {APP}")
    sys.exit(1)
if not MODULE_SOURCE.is_file():
    print(f"STOP: Could not find {MODULE_SOURCE}")
    sys.exit(1)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
def backup(path):
    target = path.with_name(path.name + f".before_GL_drilldown_{stamp}.bak")
    shutil.copy2(path, target)
    print(f"Backup created: {target.name}")

source = APP.read_text(encoding="utf-8")
# Insert registration on the canonical Flask app only.
if "from backend.ap_gl_drilldown import ap_gl_drilldown_bp" not in source:
    anchor = "app.register_blueprint(vat_tax_bp)"
    if anchor not in source:
        print("STOP: Expected Flask blueprint registration anchor not found. No app changes made.")
        sys.exit(2)
    backup(APP)
    addition = (
        anchor
        + "\n\n# Read-only GL account drill-down / T-account route.\n"
        + "from backend.ap_gl_drilldown import ap_gl_drilldown_bp\n"
        + "app.register_blueprint(ap_gl_drilldown_bp)"
    )
    source = source.replace(anchor, addition, 1)
    APP.write_text(source, encoding="utf-8")
    print("Registered GL drill-down blueprint in backend/ap_app.py.")
else:
    print("GL blueprint registration already exists; app file not changed.")

# Patch only the project's launcher route probe, so an old running server
# cannot be mistaken for a server that has loaded the new GL route.
launchers = [p for p in (ROOT / "START_AP.bat", ROOT / "START_AP_FIXED.bat") if p.is_file()]
patched = 0
for launcher in launchers:
    batch = launcher.read_text(encoding="utf-8", errors="replace")
    if "/api/accounting/gl-drilldown/status" in batch:
        print(f"{launcher.name}: GL route readiness check already present.")
        continue
    old = (
        'if not "!ROUTE_STATUS!"=="000" set "PORT_OCCUPIED=1"\n'
        "exit /b 0"
    )
    if old not in batch:
        print(f"WARNING: {launcher.name} has an unrecognized probe block; left unchanged.")
        continue
    backup(launcher)
    new = (
        'if not "!ROUTE_STATUS!"=="000" set "PORT_OCCUPIED=1"\n'
        'set "GL_ROUTE_STATUS=000"\n'
        'curl.exe -s --max-time 3 -o NUL -w "%%{http_code}" '
        '"http://127.0.0.1:8765/api/accounting/gl-drilldown/status" '
        '> "%TEMP%\\vryx_gl_route_status.txt" 2>nul\n'
        'if exist "%TEMP%\\vryx_gl_route_status.txt" '
        'set /p GL_ROUTE_STATUS=<"%TEMP%\\vryx_gl_route_status.txt"\n'
        'if not "!GL_ROUTE_STATUS!"=="200" set "ROUTE_STATUS=503"\n'
        "exit /b 0"
    )
    batch = batch.replace(old, new, 1)
    launcher.write_text(batch, encoding="utf-8")
    patched += 1
    print(f"Updated {launcher.name}: it now requires the GL route before reusing a running server.")

if not launchers:
    print("NOTE: No START_AP.bat or START_AP_FIXED.bat found. Close the existing backend console manually before restarting.")
elif patched == 0:
    print("NOTE: No launcher needed patching, or launcher format differed.")

print("\nDONE.")
print("Scope: backend/ap_app.py registration + GL route readiness probe in the existing launcher.")
print("No SQL, sequences, database schema/data, OCR, invoice, JV/JE, posting, approval, or other UI logic changed.")
print("Next: run START_AP.bat. If both launcher names exist, run your usual START_AP.bat.")
