# Time handling and session opens

## The problem

The CSV timestamps are **broker server time**: New York time + 7 hours (`("ny_close", 7)`).
Server midnight is 17:00 New York, the FX day roll. That clock has daylight saving time, but on **US rules**:

| Period | Server UTC offset | Warsaw UTC offset | Server minus Warsaw |
|---|---|---|---|
| Normal winter | +2 | +1 | +1 h |
| Normal summer | +3 | +2 | +1 h |
| March gap (about 2-3 weeks: US on summer time, EU still on winter time) | +3 | +1 | +2 h |
| Oct/Nov gap (about 1 week) | +3 | +1 | +2 h |

The data is consistent; nothing is corrupt. The issue is that the same server hour means a different real time at different
points of the year. In server time, NY 08:30 is always 15:30, London 08:00 is 10:00 (11:00 in the gap weeks) and Tokyo
09:00 is 02:00 in winter and 03:00 in summer. Any rule written as an hour number in server time therefore drifts.

## The fix

1. Convert once, on import, to **UTC** (no DST, unambiguous).
2. Define each market's open in **its own local time zone** and let the time zone database place it.
3. Only convert back to server time when you must reproduce MT5/EA hour inputs exactly.

## Pipeline order

```python
df = import_csv_data(path)
df = resample_data(df, "1min")   # first: MT5 builds H4/D1 bars on the server clock, so this reproduces them
df = unify_time(df)              # naive server clock -> tz-aware UTC index (index name: time_utc)
df = validate_data(df)           # if it rejects a tz-aware index, run it before unify_time
```

Resample before unifying. The server day is always 24 hours (it starts at the 17:00 New York roll), so resampling on the
server clock matches MT5 bars exactly; resampling after converting would start daily bars at midnight UTC instead.

## Functions (`time_utils.py`)

| Function | Purpose |
|---|---|
| `unify_time(df, server_clock=("ny_close", 7))` | Naive server index -> UTC index. Drops nonexistent/ambiguous timestamps and duplicates (and reports them). Warns if week opens do not fall at 17:00 New York, which usually means the wrong clock. Calling it on an already-UTC frame returns it unchanged. |
| `utc_to_server_time(index, server_clock)` | UTC -> naive server clock, for EA/MT5 parity. |
| `session_open_flags(index, sessions, suffix)` | Boolean column per session, true on the bar that starts at the local time. |
| `in_session_window(index, tz, "07:00", "11:00")` | Mask for a local-time window. |
| `minutes_since_open(index, tz, "08:00")` | Minutes since a local time on the same local date. |

Other clocks: `("fixed", 3)` for constant UTC+3, `("local", "Europe/Riga")` for any IANA zone.
Identify your clock with `00_data_audit.py` (week-open mode should be 17:00 New York in 98% of weeks).

## Running a function at each open

```python
tokyo  = df.index.tz_convert("Asia/Tokyo").strftime("%H:%M")
london = df.index.tz_convert("Europe/London").strftime("%H:%M")
ny     = df.index.tz_convert("America/New_York").strftime("%H:%M")

for i in np.flatnonzero(london == "08:00"):
    london_open(df, i)       # i = row position of the open bar
```

For one chronological loop over all sessions, build
`sorted([(i, "london") for i in ...] + [(i, "ny") for i in ...])`.

### Avoid look-ahead

Inside the function you may use `df.iloc[:i]` and `df.open.iloc[i]`. You may not use `high`, `low` or `close` of bar `i` or later
when deciding to trade at the open.

## Default session definitions

| Market | Local time | Notes |
|---|---|---|
| Tokyo | 09:00 `Asia/Tokyo` | Always 00:00 UTC (Japan has no DST). USDJPY also spikes at the 09:55 fixing. |
| London | 08:00 `Europe/London` | Volatility already steps up at 07:00 London; test both. |
| New York | 08:00 `America/New_York` | FX convention; 08:30 is US data, 09:30 is the US equity open. |

XAUUSD (`SESSIONS_XAU`, confirm against your own seasonality plot): Shanghai 09:00 `Asia/Shanghai`, London 08:00, LBMA auctions
10:30 and 15:00 London, COMEX 08:20 New York, US data 08:30 New York, COMEX settlement 13:29 New York.

## Pitfalls

- A session is skipped if there is no bar at the open (holidays, feed gaps). Decide how your backtest treats those days.
- Weekends have no bars; do not hold positions across data gaps.
- London-NY distance is 4 hours instead of 5 in the gap weeks; flag those weeks in any London-vs-NY analysis.
- Before 2015 the feed ends Fridays about an hour early (about 16:00 New York).
- Gold feeds may open Sunday at 18:00 New York and have a daily break; the week-open warning can be a false alarm there.
- The Warsaw clock is for display only. Never use it as the internal clock (missing hour in March, repeated hour in October).