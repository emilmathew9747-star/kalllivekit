"""Pytest configuration.

Force the browser headless in tests so they don't pop a visible window, even on
a desktop with ``BROWSER_HEADLESS=false`` in ``.env.local``. ``conftest.py`` is
imported before test modules, so this runs before ``browser_toolset`` reads its
config.
"""

import os

os.environ["BROWSER_HEADLESS"] = "true"
