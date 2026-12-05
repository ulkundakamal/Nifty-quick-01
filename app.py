import json, os, time, threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from sahiapi import SahiAPI

UNDERLYING_ID = 10854
REFRESH_SECONDS = 30
PORT = int(os.environ.get("PORT", "10000"))

state = {
    "connected": False, "error": "Starting", "updated": None,
    "expiry": None, "last_price": None, "atm": None, "pcr": None,
    "ce_total": 0, "pe_total": 0, "rows": [], "timeframes": {}
}
history = []
lock = threading.Lock()
api = None

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#32106b"><title>NIFTY Quick OI</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f5fa;color:#171323;font:15px Arial,sans-serif}
header{background:linear-gradient(120deg,#26004d,#5b16a8);color:white;padding:18px 16px}
h1{font-size:23px;margin:0}.sub{opacity:.8;font-size:12px;margin-top:5px}
main{max-width:900px;margin:auto;padding:14px}.panel{background:white;border:1px solid #e7e2ed;border-radius:16px;padding:14px;margin-bottom:12px;box-shadow:0 2px 8px #24103a0a}
.top{display:grid;grid-template-columns:1fr 1fr;gap:10px}.label{font-size:12px;color:#716b7b}.value{font-size:23px;font-weight:700;margin-top:5px}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}.metric{background:#faf9fc;border:1px solid #eeeaf2;border-radius:12px;padding:12px}
.green{color:#087b42}.red{color:#c52b2b}.purple{color:#50118c}
h2{font-size:18px;margin:4px 0 12px}.tabs{display:flex;gap:8px;margin:10px 0;flex-wrap:wrap}
button{border:1px solid #d8d1e1;background:white;border-radius:22px;padding:9px 18px;font-weight:700}
button.active{background:#50118c;color:white;border-color:#50118c}
.summary{display:grid;grid-template-columns:1fr 1fr;gap:8px}.sum{border-radius:12px;padding:12px;background:#faf9fc}
.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;min-width:500px;font-size:13px}
th,td{padding:10px 7px;text-align:right;border-bottom:1px solid #eee}th{color:#6f6878;font-weight:600}
th:nth-child(3),td:nth-child(3){text-align:center}.atm{background:#f1eaff;font-weight:700}
.status{font-size:12px;color:#6d6677;overflow-wrap:anywhere}
@media(min-width:650px){.metrics{grid-template-columns:repeat(4,1fr)}}
</style></head><body>
<header><h1>📈 NIFTY Quick OI</h1><div class="sub">NIFTY 50 · SAHI Market Data · Refresh 30 seconds</div></header>
<main>
<section class="panel">
<div class="top">
<div><div class="label">NIFTY 50 SPOT</div><div class="value" id="spot">—</div></div>
<div><div class="label">EXPIRY</div><div class="value" id="expiry">—</div></div>
</div>
<div class="metrics" style="margin-top:14px">
<div class="metric"><div class="label">ATM STRIKE</div><div class="value purple" id="atm">—</div></div>
<div class="metric"><div class="label">PCR (TOTAL OI)</div><div class="value purple" id="pcr">—</div></div>
<div class="metric"><div class="label">TOTAL CALL OI</div><div class="value red" id="ce">—</div></div>
<div class="metric"><div class="label">TOTAL PUT OI</div><div class="value green" id="pe">—</div></div>
</div></section>
<section class="panel"><h2>Change in Open Interest</h2>
<div class="tabs"><button data-t="2" class="active" onclick="choose(2)">2 Min</button><button data-t="3" onclick="choose(3)">3 Min</button><button data-t="5" onclick="choose(5)">5 Min</button></div>
<div class="summary">
<div class="sum"><div class="label red">CALL OI CHANGE</div><div class="value red" id="callDelta">—</div></div>
<div class="sum"><div class="label green">PUT OI CHANGE</div><div class="value green" id="putDelta">—</div></div>
</div></section>
<section class="panel"><h2>ATM ± 5 Strikes</h2><div class="tablewrap"><table><thead><tr><th>CE OI</th><th>CE Δ OI</th><th>STRIKE</th><th>PE Δ OI</th><th>PE OI</th></tr></thead><tbody id="rows"><tr><td colspan="5">Waiting for data…</td></tr></tbody></table></div></section>
<section class="panel status" id="status">Connecting to SAHI…</section>
<div class="status" style="padding:4px 2px">OI data is informational, not a trading recommendation. Changes are calculated from snapshots collected by this service.</div>
</main>
<script>
let tf=2, latest=null; const fmt=v=>v==null?'—':Number(v).toLocaleString('en-IN',{maximumFractionDigits:2});
const signed=v=>v==null?'—':(v>0?'+':'')+fmt(v);
function choose(t){tf=t;document.querySelectorAll('button[data-t]').forEach(b=>b.classList.toggle('active',Number(b.dataset.t)===t));render()}
function render(){if(!latest)return;let d=latest;['spot','expiry','atm','pcr','ce','pe'].forEach(k=>document.getElementById(k).textContent=fmt(d[k]));
let totals=d.timeframes?.[String(tf)]||{};document.getElementById('callDelta').textContent=signed(totals.ce);
document.getElementById('putDelta').textContent=signed(totals.pe);
document.getElementById('rows').innerHTML=(d.rows||[]).map(r=>`<tr class="${r.is_atm?'atm':''}"><td class="red">${fmt(r.ce_oi)}</td><td class="red">${signed(r['ce_'+tf+'m'])}</td><td>${fmt(r.strike)}</td><td class="green">${signed(r['pe_'+tf+'m'])}</td><td class="green">${fmt(r.pe_oi)}</td></tr>`).join('')||'<tr><td colspan="5">No option rows</td></tr>';
document.getElementById('status').textContent=(d.connected?'CONNECTED':'NOT CONNECTED')+' · Last update: '+(d.updated||'—')+(d.error?' · '+d.error:'')}
async function load(){try{latest=await(await fetch('/data',{cache:'no-store'})).json();render()}catch(e){document.getElementById('status').textContent='Dashboard connection error: '+e}}
load();setInterval(load,5000);
</script></body></html>"""

def num(v):
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0

def make_api():
    key = os.environ["SAHI_KEY_ID"].strip()
    secret = os.environ["SAHI_SECRET"].strip()
    # Prefer a TOTP seed so the cloud service can generate fresh codes automatically.
    totp_seed = os.environ.get("SAHI_TOTP_SECRET", "").strip()
    totp_code = os.environ.get("SAHI_TOTP_CODE", "").strip()
    totp = None
    if totp_seed:
        import pyotp
        totp = pyotp.TOTP(totp_seed).now()
    elif totp_code:
        totp = totp_code
    return SahiAPI.from_credentials(
        key, secret, totp=totp,
        scopes=[SahiAPI.SCOPE_MARKETDATA_READ]
    )

def get_strike(item):
    for k in ("strike_price", "strike", "strikePrice"):
        if item.get(k) is not None:
            return num(item[k])
    return 0.0

def poll_loop():
    global api
    while True:
        try:
            if api is None:
                api = make_api()
            chain = api.get_option_chain(UNDERLYING_ID)
            strikes = chain.get("strikes") or []
            raw_ltp = num(chain.get("last_price"))
            # SAHI market prices are commonly represented in paise; convert only when clearly so.
            spot = raw_ltp / 100 if raw_ltp > 100000 else raw_ltp
            now = time.time()
            parsed, snap = [], {}
            ce_total = pe_total = 0.0
            for item in strikes:
                strike = get_strike(item)
                if not strike:
                    continue
                ce, pe = item.get("ce") or {}, item.get("pe") or {}
                co, po = num(ce.get("open_interest")), num(pe.get("open_interest"))
                ce_total += co
                pe_total += po
                key = str(strike)
                snap[key] = {"ce": co, "pe": po}
                parsed.append({"strike": strike, "ce_oi": co, "pe_oi": po})
            history.append((now, snap))
            history[:] = history[-700:]
            atm = min((r["strike"] for r in parsed), key=lambda x: abs(x-spot)) if parsed and spot else None

            def delta(strike, side, seconds):
                target = now - seconds
                old = None
                for ts, values in reversed(history[:-1]):
                    if ts <= target and str(strike) in values:
                        old = values[str(strike)][side]
                        break
                return None if old is None else snap[str(strike)][side] - old

            selected = sorted(parsed, key=lambda r: abs(r["strike"]-atm))[:11] if atm is not None else parsed[:11]
            selected.sort(key=lambda r: r["strike"])
            rows = []
            for r in selected:
                row = dict(r, is_atm=(r["strike"] == atm))
                for minutes in (2, 3, 5):
                    row[f"ce_{minutes}m"] = delta(r["strike"], "ce", minutes*60)
                    row[f"pe_{minutes}m"] = delta(r["strike"], "pe", minutes*60)
                rows.append(row)
            timeframe_totals = {}
            for minutes in (2, 3, 5):
                ce_delta = delta(atm, "ce", minutes*60) if atm is not None else None
                pe_delta = delta(atm, "pe", minutes*60) if atm is not None else None
                # Summary values below are ATM-strike changes; per-strike values remain in the table.
                timeframe_totals[str(minutes)] = {"ce": ce_delta, "pe": pe_delta}
            with lock:
                state.update(connected=True, error="", updated=datetime.now().strftime("%d-%b %Y %H:%M:%S"),
                    expiry=chain.get("expiry"), last_price=spot, atm=atm,
                    pcr=round(pe_total/ce_total, 3) if ce_total else None,
                    ce_total=ce_total, pe_total=pe_total, rows=rows, timeframes=timeframe_totals)
        except Exception as e:
            with lock:
                state.update(connected=False, error=f"{type(e).__name__}: {e}")
            # If auth/session expired, attempt a fresh login on the next poll.
            api = None
        time.sleep(REFRESH_SECONDS)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        elif path == "/data":
            with lock:
                body = json.dumps(state).encode()
            ctype = "application/json; charset=utf-8"
        elif path == "/health":
            body, ctype = b'{"ok":true}', "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass

def main():
    required = ("SAHI_KEY_ID", "SAHI_SECRET")
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))
    threading.Thread(target=poll_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"NIFTY Quick OI listening on port {PORT}")
    server.serve_forever()

if __name__ == "__main__":
    main()
