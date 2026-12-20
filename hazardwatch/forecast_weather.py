"""Validate archived forecasts for an 18:00 London issue on D-1."""
import numpy as np
import pandas as pd

FIELDS = ['forecast_rain_mm', 'forecast_max_c', 'forecast_gust_ms']
KEYS = ['day', 'borough']


def as_of_weather(frame, keys):
    """Pick the latest forecast actually available by each forecast issue."""
    frame = frame.copy()
    frame['day'] = pd.to_datetime(frame.day,format='%Y-%m-%d',errors='raise')
    for col in ('issued_utc','available_utc'):
        if not frame[col].astype(str).str.endswith(('Z','+00:00')).all():
            raise ValueError('Weather timestamps must explicitly identify UTC')
        frame[col] = pd.to_datetime(frame[col],utc=True,format='ISO8601')
    if (frame[KEYS].isna().any().any() or (frame.available_utc < frame.issued_utc).any()
            or frame.duplicated(KEYS+['issued_utc','available_utc']).any()):
        raise ValueError('Invalid or ambiguous forecast vintage')
    cutoff = (frame.day - pd.Timedelta(hours=6)).dt.tz_localize('Europe/London').dt.tz_convert('UTC')
    eligible = frame[frame.available_utc <= cutoff].sort_values(['issued_utc','available_utc'])
    latest = eligible.drop_duplicates(KEYS,keep='last')
    selected = keys[KEYS].merge(latest,on=KEYS,how='left',validate='one_to_one')
    values = selected[FIELDS].astype(float)
    if (not np.isfinite(values).all().all() or (values.forecast_rain_mm<0).any()
            or (values.forecast_gust_ms<0).any()):
        raise ValueError('Incomplete or invalid issue-time weather coverage')
    values.index = keys.index
    return values
