"""Test configuration: isolated temp database and model dir, fake FIRMS key, no real network."""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fireline_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["ML_MODEL_DIR"] = str(_TMP / "ml_models")
os.environ["NASA_FIRMS_MAP_KEY"] = "TESTKEY0123456789"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["AI_FALLBACK_ENABLED"] = "false"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"  # unroutable port: Ollama always unavailable in tests
os.environ["FIRMS_LIVE_SOURCES"] = "VIIRS_NOAA20_NRT,MODIS_NRT"
# Engine-behaviour tests call engine endpoints directly; auth enforcement on those routes is tested in test_security.py
# (which switches this off at runtime). Production default is false.
os.environ["AUTH_ENGINE_READS_PUBLIC"] = "true"
os.environ["AUTH_SCRYPT_N"] = str(2 ** 14)  # faster tests; production default is 2**17 (tested separately)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

VIIRS_CSV = """latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight
11.41234,76.70011,331.5,0.39,0.36,2026-12-20,0812,N20,VIIRS,n,2.0NRT,295.1,4.2,D
11.52000,76.81000,356.2,0.40,0.37,2026-12-20,0812,N20,VIIRS,h,2.0NRT,300.3,18.9,D
11.60000,76.90000,300.0,0.40,0.37,2026-12-20,2005,N20,VIIRS,l,2.0NRT,290.0,1.1,N
13.00000,78.00000,330.0,0.40,0.37,2026-12-20,0812,N20,VIIRS,h,2.0NRT,300.0,5.0,D
,76.50000,330.0,0.40,0.37,2026-12-20,0812,N20,VIIRS,h,2.0NRT,300.0,5.0,D
"""

MODIS_CSV = """latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_t31,frp,daynight
11.30000,76.60000,320.4,1.0,1.0,2026-12-21,530,Aqua,MODIS,85,6.1NRT,295.0,12.5,D
11.31000,76.61000,310.1,1.0,1.0,2026-12-21,530,Aqua,MODIS,25,6.1NRT,294.0,3.5,D
"""


@pytest.fixture(scope="session")
def tmp_root():
    return _TMP
