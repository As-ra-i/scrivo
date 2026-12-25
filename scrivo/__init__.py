"""Scrivo — macOS on-device voice recognition."""

import sys

__version__ = "1.2.0"
STABLE_BUNDLE_IDENTIFIER = "io.github.as-ra-i.scrivo"
BETA_BUNDLE_IDENTIFIER = STABLE_BUNDLE_IDENTIFIER + ".beta"
BETA_NAME = "Scrivo Beta"
BETA_BUILD = "22"

# A packaged beta gets its channel from the signed bundle, never a user
# preference or an environment variable inherited when starting Scrivo.
IS_BETA = False
if getattr(sys, "frozen", False):
    from Foundation import NSBundle
    IS_BETA = NSBundle.mainBundle().bundleIdentifier() == BETA_BUNDLE_IDENTIFIER

APP_BUNDLE_IDENTIFIER = BETA_BUNDLE_IDENTIFIER if IS_BETA else STABLE_BUNDLE_IDENTIFIER
APP_NAME = BETA_NAME if IS_BETA else "Scrivo"
