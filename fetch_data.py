"""Daily job. Reads NSE's daily full bhavcopy and keeps two files up to date:
  data.json    latest closing prices for every NSE stock
  history.json adjusted daily closes since 2016 for the stocks listed in TRACK
Safe to run again at any time: it continues from the last date already saved.
Uses only the Python standard library. No keys or logins are needed."""
import csv, io, json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone, date

IST = timezone(timedelta(hours=5, minutes=30))
URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
START = date(2016, 1, 1)
TIME_LIMIT = 100 * 60  # stop after 100 minutes; run again to continue
TRACK = ("HDFCBANK ICICIBANK SBIN AXISBANK KOTAKBANK TCS INFY HCLTECH TECHM WIPRO RELIANCE ONGC NTPC POWERGRID "
         "COALINDIA TATASTEEL JSWSTEEL HINDALCO BAJFINANCE BAJAJFINSV SHRIRAMFIN JIOFIN SBILIFE HDFCLIFE MARUTI M&M "
         "BAJAJ-AUTO EICHERMOT TMPV HINDUNILVR ITC NESTLEIND TATACONSUM SUNPHARMA CIPLA DRREDDY APOLLOHOSP MAXHEALTH "
         "BHARTIARTL LT BEL ADANIPORTS ADANIENT ULTRACEMCO GRASIM TITAN ASIANPAINT TRENT ETERNAL INDIGO").split()


def fetch(day):
    url = URL.format(d=day.strftime("%d%m%Y"))
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print(f"{day}: HTTP {e.code}")
        except Exception as e:
            print(f"{day}: {e}")
        time.sleep(1.5)
    return None


def parse(text):
    try:
        return _parse(text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n"))
    except (csv.Error, UnicodeError, ValueError) as e:
        print(f"  skipped a file that could not be read: {e}")
        return None


def _parse(text):
    rd = csv.DictReader(io.StringIO(text), skipinitialspace=True)
    if not rd.fieldnames:
        return None
    rd.fieldnames = [h.strip().upper() for h in rd.fieldnames]
    if not {"SYMBOL", "SERIES", "PREV_CLOSE", "CLOSE_PRICE"}.issubset(rd.fieldnames):
        return None
    out = {}
    for row in rd:
        row = {k: v.strip() for k, v in row.items() if k and isinstance(v, str)}
        if row.get("SERIES") != "EQ":
            continue
        try:
            c, p = float(row["CLOSE_PRICE"]), float(row["PREV_CLOSE"])
        except (ValueError, KeyError):
            continue
        if c > 0 and p > 0:
            out[row["SYMBOL"]] = (c, p)
    return out


def add_day(hist, day, stocks):
    n = len(hist["dates"])
    for sym in TRACK:
        arr = hist["s"].setdefault(sym, [None] * n)
        q = stocks.get(sym)
        if not q:
            arr.append(None)
            continue
        c, p = q
        last = next((v for v in reversed(arr) if v is not None), None)
        if last:
            f = p / last
            if abs(f - 1) > 2e-3:  # split, bonus or similar: rescale older prices
                arr[:] = [None if v is None else round(v * f, 4) for v in arr]
        arr.append(round(c, 2))
    hist["dates"].append(day.isoformat())


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save_history(hist):
    with open("history.json", "w") as f:
        json.dump(hist, f, separators=(",", ":"))


def main(today=None, start=START):
    today = today or datetime.now(IST).date()
    hist = load("history.json", {"dates": [], "s": {}})
    day = date.fromisoformat(hist["dates"][-1]) + timedelta(days=1) if hist["dates"] else start
    t0, latest, finished, added, bad = time.time(), None, True, 0, 0
    try:
        while day <= today:
            if time.time() - t0 > TIME_LIMIT:
                finished = False
                print("Time limit reached. Run again to continue.")
                break
            if day.weekday() < 5:
                try:
                    text = fetch(day)
                    stocks = parse(text) if text else None
                    if stocks and len(stocks) > 500:
                        add_day(hist, day, stocks)
                        latest, added = (day, stocks), added + 1
                        if added % 200 == 0:
                            save_history(hist)
                            print(f"  checkpoint: {day}")
                    time.sleep(0.15)
                except Exception as e:
                    bad += 1
                    print(f"{day}: skipped ({type(e).__name__}: {e})")
            day += timedelta(days=1)
    finally:
        save_history(hist)
    print(f"History: added {added} days, skipped {bad}, now {len(hist['dates'])} days up to {hist['dates'][-1] if hist['dates'] else 'none'}")
    if latest and finished:
        old = load("data.json", {}).get("asof", "")
        if latest[0].isoformat() >= old:
            with open("data.json", "w") as f:
                json.dump({"asof": latest[0].isoformat(), "source": "NSE sec_bhavdata_full",
                           "stocks": {s: {"c": c, "p": p} for s, (c, p) in latest[1].items()}}, f, separators=(",", ":"))
            print(f"Saved {len(latest[1])} stocks for {latest[0]}")
    elif not hist["dates"]:
        sys.exit("No NSE files found")


if __name__ == "__main__":
    main()
