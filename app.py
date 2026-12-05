import json
import os
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from sahiapi import SahiAPI

UNDERLYING_ID = 10854
REFRESH_SECONDS = 30
PORT = int(os.environ.get("PORT", "10000"))

state = {
    "connected": False,
    "error": "Starting",
    "updated": None,
    "expiry": None,
    "last_price": None,
    "atm": None,
    "pcr": None,
    "ce_total": 0,
    "pe_total": 0,
    "rows": [],
    "timeframes": {},
}

history = []
lock = threading.Lock()
api = None

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#32106b">
<title>NIFTY Quick OI</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f6f5fa;color:#171323;font:15px Arial,sans-serif}
header{background:linear-gradient(120deg,#26004d,#5b16a8);color:white;padding:18px 16px}
h1{font-size:23px;margin:0}.sub{opacity:.8;font-size:12px;margin-top:5px}
main{max-width:900px;margin:auto;padding:14px}
.panel{background:white;border:1px solid #e7e2ed;border-radius:16px;padding:14px;margin-bottom:12px;box-shadow:0 2px 8px #24103a0a}
.top{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.label{font-size:12px;color:#716b7b}.value{font-size:23px;font-weight:700;margin-top:5px}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}
.metric{background:#faf9fc;border:1px solid #eeeaf2;border-radius:12px;padding:12px}
.green{color:#087b42}.red{color:#c52b2b}.purple{color:#50118c}
h2{font-size:18px;margin:4px 0 12px}
.tabs{display:flex;gap:8px;margin:10px 0;flex-wrap:wrap}
button{border:1px solid #d8d1e1;background:white;border-radius:22px;padding:9px 18px;font-weight:700}
button.active{background:#50118c;color:white;border-color:#50118c}
.summary{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.sum{border-radius:12px;padding:12px;background:#faf9fc}
.tablewrap{overflow:auto}
table{border-collapse:collapse;width:100%;min-width:500px;font-size:13px}
th,td{padding:10px 7px;text-align:right;border-bottom:1px solid #eee}
th{color:#6f6878;font-weight:600}
th:nth-child(3),td:nth-child(3){text-align:center}
.atm{background:#f1eaff;font-weight:700}
.status{font-size:12px;color:#6d6677;overflow-wrap:anywhere}
@media(min-width:650px){.metrics{grid-template-columns:repeat(4,1fr)}}
/* Mobile: fit all five option-chain columns on screen without horizontal scrolling. */
@media(max-width:480px){
  /* Compact vertical layout: show more dashboard content on one phone screen. */
  header{padding:10px 12px}
  h1{font-size:19px}
  .sub{font-size:10px;margin-top:3px}
  main{padding:6px}
  .panel{padding:8px;margin-bottom:7px;border-radius:11px}
  h2{font-size:15px;margin:2px 0 7px}
  .top{gap:6px}
  .metrics{gap:6px;margin-top:8px!important}
  .metric{padding:8px;border-radius:10px}
  .label{font-size:9px;line-height:1.2}
  .value{font-size:17px;margin-top:3px}
  .tabs{gap:6px;margin:6px 0}
  button{padding:6px 13px;font-size:12px}
  .summary{gap:6px}
  .sum{padding:8px;border-radius:9px}
  .tablewrap{overflow-x:hidden}
  table{width:100%;min-width:0;table-layout:fixed;font-size:9px}
  th,td{padding:6px 1px;font-size:9px;white-space:nowrap;letter-spacing:-.35px}
  th:nth-child(1),td:nth-child(1){width:21%}
  th:nth-child(2),td:nth-child(2){width:17%}
  th:nth-child(3),td:nth-child(3){width:24%}
  th:nth-child(4),td:nth-child(4){width:17%}
  th:nth-child(5),td:nth-child(5){width:21%}
  .status{font-size:10px}
}
</style>
</head>
<body>
<header><h1>📈 NIFTY Quick OI</h1><div class="sub">NIFTY 50 · SAHI Market Data · Refresh every 30 seconds</div></header>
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
<div class="tabs">
<button data-t="2" class="active" onclick="choose(2)">2 Min</button>
<button data-t="3" onclick="choose(3)">3 Min</button>
<button data-t="5" onclick="choose(5)">5 Min</button>
</div>
<div class="summary">
<div class="sum"><div class="label red">CALL OI CHANGE (ALL STRIKES)</div><div class="value red" id="callDelta">—</div></div>
<div class="sum"><div class="label green">PUT OI CHANGE (ALL STRIKES)</div><div class="value green" id="putDelta">—</div></div>
</div></section>
<section class="panel"><h2>ATM ± 5 Strikes</h2>
<div class="tablewrap"><table><thead><tr>
<th>CE OI</th><th>CE Δ OI</th><th>STRIKE</th><th>PE Δ OI</th><th>PE OI</th>
</tr></thead><tbody id="rows"><tr><td colspan="5">Waiting for data…</td></tr></tbody></table></div>
</section>
<section class="panel status" id="status">Connecting to SAHI…</section>
<div class="status" style="padding:4px 2px">OI data is informational, not a trading recommendation. Changes are calculated from snapshots collected by this service.</div>
</main>
<script>
let tf=2,latest=null;
const fmt=v=>v==null?'—':Number(v).toLocaleString('en-IN',{maximumFractionDigits:2});
const signed=v=>v==null?'—':(v>0?'+':'')+fmt(v);
const setText=(id,t)=>{document.getElementById(id).textContent=t;};
function fmtExpiry(v){
 if(v==null||v==='')return '—';
 let dt;
 if(typeof v==='number'||/^\d+$/.test(String(v))){
  let n=Number(v); if(n<1e11)n*=1000; dt=new Date(n);
 }else{
  dt=new Date(v);
 }
 if(isNaN(dt.getTime()))return String(v);
 return dt.toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'Asia/Kolkata'});
}
function choose(t){
 tf=t;
 document.querySelectorAll('button[data-t]').forEach(b=>b.classList.toggle('active',Number(b.dataset.t)===t));
 render();
}
function render(){
 if(!latest)return;
 const d=latest;
 setText('spot',fmt(d.last_price));
 setText('expiry',fmtExpiry(d.expiry));
 setText('atm',fmt(d.atm));
 setText('pcr',fmt(d.pcr));
 setText('ce',fmt(d.ce_total));
 setText('pe',fmt(d.pe_total));
 const totals=d.timeframes?.[String(tf)]||{};
 setText('callDelta',signed(totals.ce));
 setText('putDelta',signed(totals.pe));
 document.getElementById('rows').innerHTML=(d.rows||[]).map(r=>
 `<tr class="${r.is_atm?'atm':''}"><td class="red">${fmt(r.ce_oi)}</td><td class="red">${signed(r['ce_'+tf+'m'])}</td><td>${fmt(r.strike)}</td><td class="green">${signed(r['pe_'+tf+'m'])}</td><td class="green">${fmt(r.pe_oi)}</td></tr>`
 ).join('')||'<tr><td colspan="5">No option rows</td></tr>';
 setText('status',(d.connected?'CONNECTED':'NOT CONNECTED')+
 ' · Last update: '+(d.updated||'—')+(d.error?' · '+d.error:''));
}
async function load(){
 try{latest=await(await fetch('/data',{cache:'no-store'})).json();render();}
 catch(e){document.getElementById('status').textContent='Dashboard connection error: '+e;}
}
load();setInterval(load,5000);
</script>
</body>
</html>"""

def number(value):
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0

def make_api():
    key_id = os.environ["SAHI_KEY_ID"].strip()
    secret = os.environ["SAHI_SECRET"].strip()

    # Preferred for unattended hosting: Base32 TOTP seed from authenticator setup.
    # Do not put the changing 6-digit authenticator code in SAHI_TOTP_SECRET.
    totp_seed = os.environ.get("SAHI_TOTP_SECRET", "").strip()
    totp_code = os.environ.get("SAHI_TOTP_CODE", "").strip()
    totp = None

    if totp_seed:
        import pyotp
        totp = pyotp.TOTP(totp_seed.replace(" ", "").upper()).now()
    elif totp_code:
        # A 6-digit code is only a temporary login code; it cannot refresh by itself.
        totp = totp_code

    return SahiAPI.from_credentials(
        key_id,
        secret,
        totp=totp,
        scopes=[SahiAPI.SCOPE_MARKETDATA_READ],
    )

def get_leg_oi(leg):
    if not isinstance(leg, dict):
        return 0.0
    return number(leg.get("open_interest"))

def poll_loop():
    global api
    while True:
        try:
            if api is None:
                api = make_api()

            chain = api.get_option_chain(UNDERLYING_ID)
            raw_ltp = number(chain.get("last_price"))
            # Sahi prices and strikes are paise; dashboard displays rupees.
            spot = raw_ltp / 100 if raw_ltp else None

            now = time.time()
            parsed = []
            snapshot = {}
            ce_total = 0.0
            pe_total = 0.0

            for item in chain.get("strikes") or []:
                # API strike is paise, while the UI displays rupees.
                strike = number(item.get("strike")) / 100
                if not strike:
                    continue

                ce = item.get("ce")
                pe = item.get("pe")
                ce_oi = get_leg_oi(ce)
                pe_oi = get_leg_oi(pe)
                ce_total += ce_oi
                pe_total += pe_oi

                strike_key = str(int(strike)) if strike.is_integer() else str(strike)
                snapshot[strike_key] = {"ce": ce_oi, "pe": pe_oi}
                parsed.append({"strike": strike, "ce_oi": ce_oi, "pe_oi": pe_oi})

            history.append((now, snapshot))
            history[:] = history[-800:]

            atm = min((r["strike"] for r in parsed), key=lambda x: abs(x-spot)) if parsed and spot else None

            def delta(strike, side, seconds):
                if strike is None:
                    return None
                strike_key = str(int(strike)) if float(strike).is_integer() else str(strike)
                target = now - seconds
                for ts, old_values in reversed(history[:-1]):
                    if ts <= target and strike_key in old_values:
                        return snapshot[strike_key][side] - old_values[strike_key][side]
                return None

            selected = sorted(parsed, key=lambda r: abs(r["strike"]-atm))[:11] if atm is not None else parsed[:11]
            selected.sort(key=lambda r: r["strike"])
            rows = []
            for row in selected:
                out = dict(row, is_atm=(row["strike"] == atm))
                for minutes in (2, 3, 5):
                    out[f"ce_{minutes}m"] = delta(row["strike"], "ce", minutes*60)
                    out[f"pe_{minutes}m"] = delta(row["strike"], "pe", minutes*60)
                rows.append(out)

            timeframes = {}
            for minutes in (2, 3, 5):
                # Sum OI change across the full option chain, not ATM alone.
                ce_change = delta_total = None
                target = now - minutes*60
                old_snapshot = None
                for ts, old_values in reversed(history[:-1]):
                    if ts <= target:
                        old_snapshot = old_values
                        break
                if old_snapshot is not None:
                    old_ce = sum(v["ce"] for v in old_snapshot.values())
                    old_pe = sum(v["pe"] for v in old_snapshot.values())
                    ce_change = ce_total - old_ce
                    delta_total = pe_total - old_pe
                timeframes[str(minutes)] = {"ce": ce_change, "pe": delta_total}

            with lock:
                state.update(
                    connected=True,
                    error="",
                    updated=datetime.now().strftime("%d-%b %Y %H:%M:%S"),
                    expiry=chain.get("expiry"),
                    last_price=spot,
                    atm=atm,
                    pcr=round(pe_total/ce_total, 3) if ce_total else None,
                    ce_total=ce_total,
                    pe_total=pe_total,
                    rows=rows,
                    timeframes=timeframes,
                )

        except Exception as exc:
            with lock:
                state.update(connected=False, error=f"{type(exc).__name__}: {exc}")
            # Re-create the client on the next cycle after an API/authentication error.
            api = None

        time.sleep(REFRESH_SECONDS)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = PAGE.encode()
            content_type = "text/html; charset=utf-8"
        elif path == "/data":
            with lock:
                body = json.dumps(state).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/health":
            body = b'{"ok":true}'
            content_type = "application/json"
        else:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass

def main():
    required = ("SAHI_KEY_ID", "SAHI_SECRET")
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))

    threading.Thread(target=poll_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"NIFTY Quick OI listening on port {PORT}", flush=True)
    server.serve_forever()

if __name__ == "__main__":
    main()

