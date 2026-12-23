"""FIRELINE 360 platform layer: shared services built AROUND the intelligence engines.

The engines (Nilgiris: app/ml + app/services; BLACKOUT: app/competition/blackout) are consumed only through the
read-only adapters in app.platform.engines. Nothing in this package changes their artifacts, features or predictions.
"""
from app.version import VERSION as PLATFORM_VERSION  # noqa: E402,F401  (single version source)
