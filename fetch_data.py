"""Download NSE's daily full bhavcopy and save closing prices to data.json.
Uses only the Python standard library. No keys or logins are needed."""
import csv, io, json, sys, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


def fetch(day):
    url = URL.format(d=day.strftime("%d%m%Y"))
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        print(f"{day}: HTTP {e.code}")
    except Exception as e:
        print(f"{day}: {e}")
    return None


def parse(text):
    rd = csv.DictReader(io.StringIO(text), skipinitialspace=True)
    rd.fieldnames = [h.strip().upper() for h in rd.fieldnames]
    need = {"SYMBOL", "SERIES", "PREV_CLOSE", "CLOSE_PRICE"}
    if not need.issubset(rd.fieldnames):
        raise SystemExit("Unexpected columns: " + ", ".join(rd.fieldnames))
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
            out[row["SYMBOL"]] = {"c": c, "p": p}
    return out


def main():
    today = datetime.now(IST).date()
    for i in range(10):
        day = today - timedelta(days=i)
        if day.weekday() >= 5:
            continue
        text = fetch(day)
        if not text:
            continue
        stocks = parse(text)
        if len(stocks) < 500:
            print(f"{day}: only {len(stocks)} stocks, skipping")
            continue
        with open("data.json", "w") as f:
            json.dump({"asof": day.isoformat(), "source": "NSE sec_bhavdata_full", "stocks": stocks}, f, separators=(",", ":"))
        print(f"Saved {len(stocks)} stocks for {day}")
        return
    sys.exit("No NSE file found in the last 10 days")


if __name__ == "__main__":
    main()
