"""Canonical VRYX AP entry point with automatic screen fitting."""
from backend.ap_app import app, start_worker
from backend.ap_config import settings
from backend.screen_fit import install_screen_fit

# Applied automatically for every browser session; no user setting required.
install_screen_fit(app)

if __name__ == "__main__":
    start_worker()
    app.run(host=settings.HOST, port=settings.PORT, debug=False)
