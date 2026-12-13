import numpy as np
import pandas as pd

# Server clocks (specify how the CSV timestamps relate to real time):
#   ('ny_close', 7)           server = New York wall time + 7h  (GMT+2 winter / GMT+3 summer, US DST dates)
#   ('fixed', 3)              constant UTC+3 all year
#   ('local', 'Europe/Riga')  any IANA zone (DST-aware)
# Your data was identified as ('ny_close', 7) by the clock audit.
DEFAULT_SERVER_CLOCK = ('ny_close', 7)


def unify_time(df: pd.DataFrame, server_clock: tuple = DEFAULT_SERVER_CLOCK, drop_invalid: bool = True,
               drop_duplicates: bool = True, verify: bool = True) -> pd.DataFrame:
    """Convert a naive broker/server-clock index to a tz-aware UTC index.

    Call it AFTER resample_data(): MT5 bars (H4, D1) are defined on the server clock, and since
    server = NY + 7h the server day is always 24h (17:00 NY roll). Resampling on the server clock
    reproduces MT5 bars exactly; converting the finished bars to UTC afterwards keeps that.
    """
    if not isinstance(df.index, pd.DatetimeIndex):
        raise TypeError('df must have a DatetimeIndex')
    if df.index.tz is not None:
        if str(df.index.tz) == 'UTC':
            return df  # already unified
        raise ValueError('index is timezone-aware but not UTC; convert with df.tz_convert("UTC")')

    kind = server_clock[0]
    idx = df.index
    if kind == 'fixed':
        utc = (idx - pd.Timedelta(hours=float(server_clock[1]))).tz_localize('UTC')
    elif kind == 'ny_close':
        ny = idx - pd.Timedelta(hours=float(server_clock[1]))
        utc = ny.tz_localize('America/New_York', ambiguous='NaT', nonexistent='NaT').tz_convert('UTC')
    elif kind == 'local':
        utc = idx.tz_localize(server_clock[1], ambiguous='NaT', nonexistent='NaT').tz_convert('UTC')
    else:
        raise ValueError(f'unknown server clock kind: {kind!r}')

    out = df.copy()
    out.index = utc
    out.index.name = 'time_utc'

    invalid = out.index.isna()
    if invalid.any():
        if not drop_invalid:
            raise ValueError(f'{int(invalid.sum())} timestamps do not exist / are ambiguous under {server_clock}')
        print(f'  warning: dropped {int(invalid.sum())} nonexistent/ambiguous timestamps')
        out = out.loc[~invalid]

    out = out.sort_index()
    if drop_duplicates:
        dup = out.index.duplicated(keep='first')
        if dup.any():
            print(f'  warning: dropped {int(dup.sum())} duplicate timestamps')
            out = out.loc[~dup]

    if verify:
        _verify_week_open(out, server_clock)
    return out


def _verify_week_open(df_utc: pd.DataFrame, server_clock: tuple, min_share: float = 0.95) -> None:
    """Sanity check: with the right clock, FX week opens sit at 17:00 New York. Skipped for coarse bars."""
    if len(df_utc) < 1000:
        return
    spacing = df_utc.index.to_series().diff().median()
    if spacing > pd.Timedelta(hours=1):
        return
    gap = df_utc.index.to_series().diff() > pd.Timedelta(hours=40)
    opens = df_utc.index[gap.to_numpy()]
    if len(opens) < 10:
        return
    ny = opens.tz_convert('America/New_York')
    minute = np.asarray(ny.hour * 60 + ny.minute)
    share = float(np.mean(np.abs(minute - 17 * 60) <= 5))  # within 5 min of 17:00 NY
    if share < min_share:
        print(f'  warning: only {share:.0%} of week opens fall at 17:00 New York under clock {server_clock}; '
              f'the server clock is probably wrong (run the clock audit)')


def utc_to_server_time(index: pd.DatetimeIndex, server_clock: tuple = DEFAULT_SERVER_CLOCK) -> pd.DatetimeIndex:
    """UTC index -> naive server-clock index. Use it to reproduce MT5/EA hour logic exactly
    (EA inputs such as 'start hour 8' are in server time)."""
    if index.tz is None:
        raise ValueError('index must be timezone-aware (UTC)')
    kind = server_clock[0]
    if kind == 'fixed':
        return index.tz_convert('UTC').tz_localize(None) + pd.Timedelta(hours=float(server_clock[1]))
    if kind == 'ny_close':
        return index.tz_convert('America/New_York').tz_localize(None) + pd.Timedelta(hours=float(server_clock[1]))
    if kind == 'local':
        return index.tz_convert(server_clock[1]).tz_localize(None)
    raise ValueError(f'unknown server clock kind: {kind!r}')


# ---------------------------------------------------------------------------
# Sessions: define each open in the market's OWN local time. The UTC time of the open then moves with
# that market's DST automatically (London 08:00 = 07:00 UTC in summer, 08:00 UTC in winter).
# Edit the dict to taste; NY has several common definitions.
SESSIONS = {
    'tokyo':     ('Asia/Tokyo',       '09:00'),   # no DST -> always 00:00 UTC
    'london':    ('Europe/London',    '08:00'),   # volatility steps up already at 07:00 London
    'ny':        ('America/New_York', '08:00'),   # FX convention; 08:30 = US data, 09:30 = US equities
}


def session_open_flags(index_utc: pd.DatetimeIndex, sessions: dict = SESSIONS) -> pd.DataFrame:
    """Boolean column per session, True on the bar that STARTS at the local open (M1..H1 data)."""
    if index_utc.tz is None:
        raise ValueError('index must be tz-aware UTC (run unify_time first)')
    out = {}
    for name, (tz, hhmm) in sessions.items():
        loc = index_utc.tz_convert(tz)
        h, m = int(hhmm[:2]), int(hhmm[3:])
        out[f'{name}_open'] = np.asarray((loc.hour == h) & (loc.minute == m))
    return pd.DataFrame(out, index=index_utc)


def in_session_window(index_utc: pd.DatetimeIndex, tz: str, start: str, end: str) -> np.ndarray:
    """True for bars whose local start time t satisfies start <= t < end (local wall clock, DST-safe)."""
    loc = index_utc.tz_convert(tz)
    minute = np.asarray(loc.hour * 60 + loc.minute)
    s, e = int(start[:2]) * 60 + int(start[3:]), int(end[:2]) * 60 + int(end[3:])
    return (minute >= s) & (minute < e)


def minutes_since_open(index_utc: pd.DatetimeIndex, tz: str, hhmm: str) -> np.ndarray:
    """Minutes since the local open time on the same local date (negative before the open)."""
    loc = index_utc.tz_convert(tz)
    h, m = int(hhmm[:2]), int(hhmm[3:])
    return np.asarray(loc.hour * 60 + loc.minute) - (h * 60 + m)