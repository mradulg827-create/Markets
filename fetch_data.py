"""Daily job. Keeps these files up to date from NSE's free public files:
  indices.json   which companies are in Nifty 500, Nifty Bank, Nifty Pharma and so on
  data.json      latest closing prices for those companies
  history/       adjusted daily closes since 2016, one small file per company
Safe to run again at any time: it continues from the last date already saved.
Uses only the Python standard library. No keys or logins are needed."""
import csv, io, json, os, re, sys, time, urllib.request, urllib.error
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
TIME_LIMIT = 100 * 60
HOSTS = ["https://nsearchives.nseindia.com/content/indices/",
         "https://archives.nseindia.com/content/indices/",
         "https://www.niftyindices.com/IndexConstituent/"]
INDEX_FILES = {
    "Nifty 50": "ind_nifty50list.csv", "Nifty Next 50": "ind_niftynext50list.csv",
    "Nifty 500": "ind_nifty500list.csv", "Nifty 200": "ind_nifty200list.csv", "Nifty 100": "ind_nifty100list.csv",
    "Nifty Midcap 150": "ind_niftymidcap150list.csv", "Nifty Midcap 100": "ind_niftymidcap100list.csv",
    "Nifty Midcap 50": "ind_niftymidcap50list.csv", "Nifty Smallcap 250": "ind_niftysmallcap250list.csv",
    "Nifty Smallcap 100": "ind_niftysmallcap100list.csv", "Nifty LargeMidcap 250": "ind_niftylargemidcap250list.csv",
    "Nifty MidSmallcap 400": "ind_niftymidsmallcap400list.csv", "Nifty Microcap 250": "ind_niftymicrocap250_list.csv",
    "Nifty Bank": "ind_niftybanklist.csv", "Nifty Private Bank": "ind_nifty_privatebanklist.csv",
    "Nifty PSU Bank": "ind_niftypsubanklist.csv", "Nifty Financial Services": "ind_niftyfinancelist.csv",
    "Nifty IT": "ind_niftyitlist.csv", "Nifty Pharma": "ind_niftypharmalist.csv",
    "Nifty Healthcare": "ind_niftyhealthcarelist.csv", "Nifty FMCG": "ind_niftyfmcglist.csv",
    "Nifty Auto": "ind_niftyautolist.csv", "Nifty Metal": "ind_niftymetallist.csv",
    "Nifty Realty": "ind_niftyrealtylist.csv", "Nifty Energy": "ind_niftyenergylist.csv",
    "Nifty Oil and Gas": "ind_niftyoilgaslist.csv", "Nifty Media": "ind_niftymedialist.csv",
    "Nifty Consumer Durables": "ind_niftyconsumerdurableslist.csv",
    "Nifty Infrastructure": "ind_niftyinfralist.csv",
}
NIFTY50_FALLBACK = ("HDFCBANK ICICIBANK SBIN AXISBANK KOTAKBANK TCS INFY HCLTECH TECHM WIPRO RELIANCE ONGC NTPC POWERGRID "
                    "COALINDIA TATASTEEL JSWSTEEL HINDALCO BAJFINANCE BAJAJFINSV SHRIRAMFIN JIOFIN SBILIFE HDFCLIFE MARUTI M&M "
                    "BAJAJ-AUTO EICHERMOT TMPV HINDUNILVR ITC NESTLEIND TATACONSUM SUNPHARMA CIPLA DRREDDY APOLLOHOSP MAXHEALTH "
                    "BHARTIARTL LT BEL ADANIPORTS ADANIENT ULTRACEMCO GRASIM TITAN ASIANPAINT TRENT ETERNAL INDIGO").split()
TRACK = list(NIFTY50_FALLBACK)


def fn(sym):
    return re.sub(r"[^A-Za-z0-9_-]", "_", sym)


def clean(text):
    return text.replace("\ufeff", "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")


def get(url, retries=2):
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print(f"  {url}: HTTP {e.code}")
        except Exception as e:
            print(f"  {url}: {e}")
        time.sleep(1.5)
    return None


def fetch(day):
    return get(URL.format(d=day.strftime("%d%m%Y")))


def parse(text):
    try:
        return _parse(clean(text))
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
        try:
            t = float(row.get("TURNOVER_LACS", "0") or 0)
        except ValueError:
            t = 0.0
        if c > 0 and p > 0:
            out[row["SYMBOL"]] = (c, p, t)
    return out


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def build_indices(today):
    idx, names, ind = {}, {}, {}
    for disp, fname in INDEX_FILES.items():
        text = next((t for t in (get(h + fname, 1) for h in HOSTS) if t), None)
        if not text:
            print(f"  index list not available: {disp}")
            continue
        try:
            rd = csv.DictReader(io.StringIO(clean(text)), skipinitialspace=True)
            rd.fieldnames = [h.strip().lower() for h in rd.fieldnames]
            syms = []
            for r in rd:
                s = (r.get("symbol") or "").strip()
                if s:
                    syms.append(s)
                    names[s] = (r.get("company name") or "").strip() or names.get(s, "")
                    ind[s] = (r.get("industry") or "").strip() or ind.get(s, "")
        except Exception as e:
            print(f"  could not read {disp}: {e}")
            continue
        if syms:
            idx[disp] = syms
    if not idx:
        old = load("indices.json", None)
        if old:
            return old
        return {"asof": today.isoformat(), "idx": {"Nifty 50": NIFTY50_FALLBACK}, "names": {}, "ind": {}}
    out = {"asof": today.isoformat(), "idx": idx, "names": names, "ind": ind}
    with open("indices.json", "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"Index lists saved: {len(idx)} indices, {len(names)} companies")
    return out


def add_day(hist, day, stocks):
    n = len(hist["dates"])
    for sym in TRACK:
        arr = hist["s"].setdefault(sym, [None] * n)
        q = stocks.get(sym)
        if not q:
            arr.append(None)
            continue
        c, p = q[0], q[1]
        last = next((v for v in reversed(arr) if v is not None), None)
        if last:
            f = p / last
            if abs(f - 1) > 2e-3:
                arr[:] = [None if v is None else round(v * f, 4) for v in arr]
        arr.append(round(c, 2))
    hist["dates"].append(day.isoformat())


def load_history():
    dates = load("history/dates.json", {"dates": []})["dates"]
    hist = {"dates": dates, "s": {}}
    for sym in TRACK:
        d = load(f"history/{fn(sym)}.json", None)
        if d:
            arr = [None] * d["o"] + d["v"]
            hist["s"][sym] = arr + [None] * (len(dates) - len(arr))
    return hist


def save_history(hist):
    os.makedirs("history", exist_ok=True)
    with open("history/dates.json", "w") as f:
        json.dump({"dates": hist["dates"]}, f, separators=(",", ":"))
    for sym, arr in hist["s"].items():
        o = next((i for i, v in enumerate(arr) if v is not None), None)
        if o is not None:
            with open(f"history/{fn(sym)}.json", "w") as f:
                json.dump({"o": o, "v": arr[o:]}, f, separators=(",", ":"))


def main(today=None, start=START):
    global TRACK
    today = today or datetime.now(IST).date()
    indices = build_indices(today)
    TRACK = sorted({s for lst in indices["idx"].values() for s in lst} | set(NIFTY50_FALLBACK))
    print(f"Tracking {len(TRACK)} companies")
    hist = load_history()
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
            keep = set(TRACK)
            with open("data.json", "w") as f:
                json.dump({"asof": latest[0].isoformat(), "source": "NSE sec_bhavdata_full",
                           "stocks": {s: {"c": q[0], "p": q[1], "t": q[2]} for s, q in latest[1].items() if s in keep}}, f, separators=(",", ":"))
            print(f"Saved prices for {len(keep & set(latest[1]))} companies for {latest[0]}")
    elif not hist["dates"]:
        sys.exit("No NSE files found")


if __name__ == "__main__":
    main()
