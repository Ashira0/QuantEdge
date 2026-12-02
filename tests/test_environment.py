import sys
from datetime import timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
import requests


def test_environment_smoke():
    assert sys.version_info[:2] == (3, 12)
    assert sys.prefix != sys.base_prefix

    timestamps = pd.date_range("2021-01-01", periods=3, freq="h", tz=ZoneInfo("UTC"))
    increments = pd.Series(np.array([0.0, 0.01, -0.005]), index=timestamps)
    assert increments.index[-1].utcoffset() == timedelta(0)
    assert increments.sum() == pytest.approx(0.005)

    with requests.Session() as session:
        request = session.prepare_request(requests.Request("GET", "https://example.invalid/"))
    assert request.method == "GET"
    assert request.url == "https://example.invalid/"
