import base64
import hmac
import inspect
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from array import array as _array
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from sahiapi import SahiAPI

UNDERLYING_ID = 10854
REFRESH_SECONDS = int(os.environ.get("REFRESH_SECONDS", "10"))
EXTRA_EXPIRIES = 6      # how many extra (later) expiries to try to load besides the nearest
DHAN_CLIENT_ID = os.environ.get("DHAN_CLIENT_ID", "").strip()
DHAN_TOKEN = os.environ.get("DHAN_ACCESS_TOKEN", "").strip()
# (name, Dhan security id, support/resistance range in points) - BANKNIFTY and SENSEX come from Dhan
DHAN_INDICES = [("BANKNIFTY", 25, 1000), ("SENSEX", 51, 1000)]
DHAN_EXPIRIES = 2       # nearest N expiries per Dhan index (Dhan allows 1 option-chain request per 3 s)
LEVEL_RANGE = 500       # support/resistance strength is judged within +/- this many points of ATM
STRONG_RATIO = 0.8      # OI >= 80% of the window's highest OI  -> Strong
MEDIUM_RATIO = 0.5      # OI >= 50% of the window's highest OI  -> Medium
WINDOWS = (2, 3, 5, 10, 15, 30, 60, 120)   # minutes; 'day' (since 09:15) is added separately
HISTORY_KEEP = 1000     # snapshots kept (about 8 hours at 30 s)
TREND_POINTS = 600      # PCR trend points kept in memory per expiry
PORT = int(os.environ.get("PORT", "10000"))
IST = timezone(timedelta(hours=5, minutes=30))
# Optional: set DASH_PASSWORD in Render environment to protect the dashboard.
DASH_PASSWORD = os.environ.get("DASH_PASSWORD", "").strip()

ICON_192 = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAIAAADdvvtQAAAD0klEQVR42u3dv04UURiG8R2zWGGBF2Ev3oFGO4N3oFBhSJTKRBMsJEhCpWaJ3ap3YK3RO9BLsYFKGwsLMdHMnzN4zjfn92Q7Zpfj7pv3e87syDRXZrdnwFAueAsgQMjGfDZrvAsYHiDxgQYCB4IGAgcC+jZQI0LgQMg3wjQQNBDswqCBwIEADQQOhCgBkh9wIHAgCBCMMEADwTYeGggcCGgdYfIDDoSMIwzQQLALgwYCBwI0EP5jgOQHGggcCBoI9eE8EIwwGGGIGyAUxNcfb1qPWV/ZLGfBzdX5po+tmPQsux+8vrJVRICKinPNfPm+7PuUaxfzZ4gDhSb/Z2cbDw2kgTIGSHzERwOJEAdCUAfyHwsj948GQvhdmHtlBK4gDQQOBA4EDHYgDRS6gwoYYRAfIwxGGCJ2kAZCogM5kRi3f5xIBAcCBwKGO5AGCtw/GggcCDU7kK8yxuTFu1ddDtu9+2Ai8XFB2ZjpefuyV8527z1MThAHqi89KU/hQBh3CnEg8QnvQBpIhDgQNJAG4kCoz4GMMCSOMCcSc1ZQk/PpRpgRRqJFyDYetvHQQBxIfDSQCHEg1OVALqrP2j9NxqePNMLkxwTjQBLEgcCBcnO0POxy2KOtxxxIAw1Mz68jux+M1gA1E3gMCMTR8nDUNQyWmJRXyP/OcyBwoLAO4TxQ3Ztou3jbeBhhRpgGQtwGmpEgEpQWIPzm8+l+6zHXV/e8URzoLw7x6fRZ95DdWH3KgThQ7/QMPp4DcaDzUJAJOJD8yA8HCqogHAgcyAwzw9JGmPiIjwYSIQ4EDpTKx5P2bwluXtof7xdqoAk50IeTve4huzVGjMRnjBHWNCU8Oqbnj7SdfYWBn0DaKxS1gEwPDoRat/ETmCC28SJkGw9oIA3EgcSHA4kQBwJ6NlDce2Wkrzz7rSrcK8MA40AiJEIcCPlGWNQGmsA17S6qh10YB+JAGgj5HCjseaD0lSe+wgQWoIHAgTgQB0LFDqR/9I8RJkJGGKKOMF9l1LsADYTsDuSCspoXoIHAgTgQB0K9DuQ8UNULGGGEiY/4aCAR4kCISCm3/d5YW/Ra98ba4uzTD7YXff/lB9uLKS0g12Me9Dyik4iFfHC9g3+uvP+203rMncvH//rRk9c7XX7L8/vHU11A7QFCOCr/S/VIDpD4wDYeRhiMMGggoG+A5AcaCBwIGgj14TwQNBA4EDQQ6gyQ/CBthEkQ7MLAgaCBwIEADQQBghGGKnZh8gPbeHAgcCBoIIADQQOBA0EDAa0O1GggJI0wwC4MHAgaCBwI0EDgQIjBT+EgXOqCYasxAAAAAElFTkSuQmCC")
ICON_512 = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAgAAAAIACAIAAAB7GkOtAAAKqklEQVR42u3dS25cRRQGYF9UYRQiwSKYk+wAhGc8dhDIyJEQeITEw0gQHCRGGCwxIiI7gGkQ2QEshQHJCCYMaVsYOe2+deue//sW0D467q6/T1V19/Ty3ht7AOR5TgsABAAAAgAAAQCAAACgjra3N+kCgAkAAAEAgAAAoJ7mBADABABA0gTgFhCACQAAAQCAAABAAABQh0NgABMAAAIAgPJ8EhjABACAAACgPLeAAGIDwPoPEMkWEIAAAEAAACAAAKipTU6BAUwAAAgAAAQAAAIAgDJ8FQSACQAAAQCAAABAAABQiJ+EBEgNALeAADLZAgIQAAAIAAAEAAACAIBC3AICiA0A6z9AJFtAAKkTgAEAwAQAQNIE4BAYwAQAgAAAQAAAIAAAEAAArJxbQACpAWD5B8hkCwhAAAAgAAAozyEwgAkAAAEAgAAAQAAAIAAAWLs2uQUEYAIAIGgCMAAAmAAAEAAACAAASvJdQAAmAAAEAAACAICa/CYwQGoAOAQGyGQLCEAAACAAABAAAAgAAApxCwjABABA1ATg/T+ACQAAAQCAAACgJLeAAEwAAAgAAMprdoAATAAARE0ARgCAzACw/ANksgUEIAAAEAAACAAAanILCMAEAIAAAEAAACAAACikTQ6BAUwAAAgAAAQAAAIAAAEAwLr5KgjgUn7/+8EcD3vz2h29Xcr0SntXF4D+S78kWJwtIGD51b/nH+LfCeCmCQC4wG/dF+Vb5oCuAXBNAAD/tfr/tcxb8lvPy4BObAEBA63+y/7pNG4BAQOyLpkAgGXeg/8QXoAAAEAAACAAAKjBITAwJkuTCQCAmSYAIQt4/28CAEAAACAAACjJLSBgTJYmEwAAAgAAAQCAAABAAABweW1y1A6Mx9JkAgBAAAAgAAC4umafDRiRpalHAGgzIAEi2QICEAAACAAAyvOTkMCILE0mAABmmwAELWAGMAEAIAAAEAAACAAA6nAIDIzJ0mQCAEAAALBDPgkMjMjSZAIAQAAAsFNuAQFjsjSZAAAQAAAIAAAEAABbaQ5agBFZmnoEgDYDEiAzAPQYsPxncgYAIAAAEAAAlOcQGBiTpckEAIAAAEAAACAAANiKD4IBI7I09QgAfQZEQCZbQAACAAABAIAAAEAAAFCIW0DAmCxNJgAABAAAO+STwLCkbx5+O8fDHt5+f+2dsTT1CAAtgEpL/7kHL5AEzBoAghb6r/4n3WLm8PYHZgAuCABNhs6r/48nXf/cw5PDd1aYAZam+TkEhsqr/4J/FAEADLEQywAEAAACAMLegxsCOMctIIgyKRUTAED8BCBkwft/pZoAABAAAFTnEBii2ATCBAAgALQAQAAAIAAAEAAAlNQmR+0QY0Wvd0uTCQAAAQCAAABAAAAgAAB4Fr4LCKL4LiA2A0CTwfqv1Ei2gAAEAABJ/CQkBLEDxJkA0GcQAUrNZAsIQAAAIAAAEAAACAAACnELCKK4BYQJAEAAaAFAJp8EhiA2gDABACAAAFK5BQRRbAJhAgAQAFoAIAAAEAAAVOcQGKI4BGYjAPQYLP9KTZ0AtBkkgFIjOQMAEAAACAAAynMLCKI4BMAEACAAtABAAAAgAACork1OWriErx98NcfDfnjnI73taUWvd0tTjwDQAhZZ+s89uCSA/mwBsdjqv8gfAgQAwy3KMgAEAImrvwwAAUDu6i8DoDNfBcGAPCf11tPABMAy78HvhxcAAgAAAQBAOX4TmBF5Wmqs54AJAIDZJgBBi/d/GqtUEwAAUROAlMWbP41VqgkAAAEAQHEOgTH/a6xSTQAARE0AQhbv/TRWqSYAAAQAAAIAgJLcAmJMnpYa6zlgAgBAAAAgAAAQAABspWkBxTx+em+mR371+pH2UioAJkftjGe7p+WvT7/oEy2vXf8sqrFKrcoWEEXMvfov9bdAAMBYK7IMQABA4uovAxAAkLv6ywAK8FUQjMk3FqjW0mQCgP97A/65GkAAACAAALiEZp+NEdlXV6qlqUMAaDJe+xZVpaZOAPqMl791VamRnAEACAAABAAAAgCAmhwCMyaHwEq1NJkAABAAAOyQD4Jh+A+qVqmYAAAQAACp3ALCBkBUtUrFBAAgALQAQAAAIAAAEAAAlOQW0JJ+eXI0x8O+/sK99ffGLSClWprmDwA9XsSjeZb+c7myv9oksPwr1dLUgS2gaqv/In8IEAAMtyjLAOAizaDVdTn+c4Hl+NGTo/0ba9sLsgekVEtTjwDQ5n6r/6cLBs/+jS+tqapVKptsAQEIAIq+/R+kAEAAACAAABAAAHTWJkftMVb0v17X01JjPQdMAAAIAAAEAAACAAABAMDSfBdQFN8Do1qlYgIAEABaAJDJT0IGMfyrVqmYAABwCGwGUKrGKtUEAIAAAEAAACAAAKikOWgJ4vxPtUrlTABoswRQqsYqNZItIIDUCUDIev+vVI1VqgkAAAEAQHUOgaPYAFCtUjEBAAgALQAQAAAIAAAEAAAluQUUxQ0Q1SqVjQDQY8u/UjVWqZlsAQEIAAAEAAACAICa3AKK4ghQtUrFBAAgALQAQAAAEMQHwYLY/VWtUjkTAPosApSqsUpNDQBNtv4rVWOVGskZAIAAAEAAACAAAKjJLaAoTgBVq1RMAAACQAsAMvkkcBDDv2qVigkAAAEAkMotoCg2AFSrVEwAAAJACwAEAAACAIDqHAJHcQCoWqViAgAwAQhZ7/+VqrFKNQEAIAAAEAAAlOQWUBQ7wKpVKpsBoMnWf6VqrFIj2QICEAAACAAAymuTnbYYK/pfr+tpqbGeAyYAAAQAAAIAAAEAgAAAYGm+CiKKj4GqVqmYAAAEgBYACAAAgvhJyCB2f1WrVEwAALgFZAZQqsYq1QQAgAAAQACwI2+9+N1aCjg+WLjUyxeweFc1turrRQAAUJlD4JD543Qt/+jjg9MVPSc1NryrJgCe6Wm9DscHp7qqsV6z5U1v2mvr6+c/3uv9Sn5py1fyJ9/3LvX47ulauqqxo3WVbQLAYUt/P3V8Ub19tZfTxx2Xqvt3T9fSVY0ds6sIABmw49dSh6XqiitU56VKYy39AoBxX1dzvJZmWq12tUL1Wa001tJfLwB0HyCRW0AAAgAAAQCAAABAAABQSJt85waACQAAAQCAAABAAABQhh+EATABACAAABAAAAgAAAppjoABQgPALSCATLaAAGInAAMAgAkAAAEAQHEOgQFMAAAIAAAEAAA1+SQwgAkAgKgJwC0gABMAAAIAAAEAgAAAQAAAsHJuAQGkBoDlHyCTLSAAAQCAAACgPIfAACYAAAQAAAIAgJqaIwAAEwAASRPAZAQAMAEAIAAAEAAACAAABAAA6+a7gABMAAAIAAAEAAA1+U1ggNQAcAgMkMkWEIAAAEAAACAAABAAABTiFhCACQCAqAnA+38AEwAASROAIwCA1ACQAACRbAEBCAAABAAAAgAAAQBAIW4BAaQGgOUfIJMtIAABAIAAAEAAAFCTW0AAJgAABAAAAgAAAQBAIW1yCAxgAgBAAAAgAAAQAACU0ZwBA6QGgAQAiGQLCEAAAJDET0ICmAAAEAAAlOcWEIAJAAABAIAAAEAAAFCIQ2AAEwAAUROA9/8AJgAABAAAAgCAktwCAjABACAAABAAAAgAAAr5B13H7Yu8A1WtAAAAAElFTkSuQmCC")

MANIFEST = json.dumps({
    "name": "NIFTY Quick OI",
    "short_name": "NIFTY OI",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#32106b",
    "theme_color": "#32106b",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
}).encode()

SERVICE_WORKER = b"self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',e=>{});"

payload = {
    "connected": False,
    "error": "Starting",
    "updated": None,
    "note": "",
    "expiries": [],
    "data": {},
}
store = {}          # per-expiry memory: history, day baseline, PCR trend
raw_sample = {}
extra_state = {"enabled": True, "value": None, "fails": 0, "note": ""}
lock = threading.Lock()
api = None
sahi_part = {"expiries": [], "data": {}}
dhan_part = {"expiries": [], "data": {}, "note": ""}
dhan_raw = {}


def merge_payload():
    """Combine NIFTY (SAHI) and BANKNIFTY/SENSEX (Dhan). Call while holding `lock`."""
    exps = [dict(e, idx="NIFTY") for e in sahi_part["expiries"]] + list(dhan_part["expiries"])
    data = dict(sahi_part["data"])
    data.update(dhan_part["data"])
    idxs = []
    for n in ["NIFTY"] + [n for n, _i, _r in DHAN_INDICES]:
        if n not in idxs and any(e.get("idx") == n for e in exps):
            idxs.append(n)
    payload.update(expiries=exps, data=data, indices=idxs, dhan_note=dhan_part["note"])


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#32106b">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="/icon-192.png">
<link rel="apple-touch-icon" href="/icon-192.png">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>NIFTY Quick OI</title>
<style>
*{box-sizing:border-box}
html,body{overflow-x:clip;max-width:100%}
body{margin:0;background:#f6f5fa;color:#171323;font:15px Arial,sans-serif}
header{background:linear-gradient(120deg,#26004d,#5b16a8);color:white;padding:18px 16px}
h1{font-size:23px;margin:0}.sub{opacity:.8;font-size:12px;margin-top:5px}
main{max-width:900px;margin:auto;padding:14px}
.panel{scroll-margin-top:50px}
#modeSw button{flex:0 0 auto;border:1px solid #cdbfe0;background:transparent;color:#fff;border-radius:14px;padding:5px 5px;font-size:11px;font-weight:700;white-space:nowrap}
#modeSw button.on{background:#fff;color:#3b1b6b}
#stocksMain{display:none;padding:10px}
.stchip{flex:0 0 auto;border:1px solid #cdbfe0;background:#fff;color:#3b1b6b;border-radius:16px;padding:6px 12px;font-size:13px;font-weight:700}
.stchip.on{border-color:#7a3bd1;background:#e9ddf7}
#stFt .stchip{padding:5px 10px;font-size:12px}
.eq3{display:grid!important;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;overflow:visible!important;white-space:nowrap}
.eq3 .stchip{padding:7px 2px;text-align:center;font-size:12.5px;min-width:0;overflow:hidden;text-overflow:clip}
.eq4{display:grid!important;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;overflow:visible!important;white-space:nowrap}
.eq5{display:grid!important;grid-template-columns:repeat(5,minmax(0,1fr));gap:4px;overflow:visible!important;white-space:nowrap}
.eq5 .stchip{padding:7px 0;text-align:center;font-size:11.5px;min-width:0;overflow:hidden;text-overflow:clip}
.eq4 .stchip{padding:7px 2px;text-align:center;font-size:12.5px;min-width:0;overflow:hidden;text-overflow:clip}
body.intra #pTod,body.intra #pChg,body.intra #pStr,body.intra #pPvb,body.intra #pHeat{display:none!important}
#pQuick{display:none}
body.intra #pQuick{display:block}
#navBar{position:sticky;top:0;z-index:20;background:#f6f2fa;border-bottom:1px solid #e0d8ea;padding:7px 8px;display:flex;gap:6px;overflow-x:auto;white-space:nowrap;-webkit-overflow-scrolling:touch}
#navBar button{flex:0 0 auto;border:1px solid #cdbfe0;background:#fff;color:#3b1b6b;border-radius:16px;padding:6px 12px;font-size:13px;font-weight:700}
#navBar button:active{background:#e9ddf7}
.panel{background:white;border:1px solid #e7e2ed;border-radius:16px;padding:14px;margin-bottom:12px;box-shadow:0 2px 8px #24103a0a}
.top{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.label{font-size:12px;color:#716b7b}.value{font-size:23px;font-weight:700;margin-top:5px}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}
.metric{background:#faf9fc;border:1px solid #eeeaf2;border-radius:12px;padding:12px}
.cl>*:not(h2){display:none!important}
.sgr{display:grid;grid-template-columns:minmax(0,1fr) 58px minmax(0,1fr);gap:6px;align-items:center;margin:0 0 6px}
.sga{background:#e4dcf6;border-radius:12px;padding:5px 0}.sga .sgcard:first-child{margin-left:5px}.sga .sgcard:last-child{margin-right:5px}
.sgcard{background:#fff;border-radius:10px;padding:7px 3px;text-align:center}
.sgup{font-size:11px;color:var(--text-secondary)}.sgnet{font-size:15px;font-weight:500;margin-top:1px}
.sgs{text-align:center;font-weight:500}.sgs small{display:block;font-size:9.5px;color:#50118c;font-weight:400}
.sgh{margin-bottom:6px;font-size:11px;font-weight:500;text-align:center}.sgh span{border-radius:8px;padding:4px 0}
.sgh .a{background:#fbe7e7;color:#c52b2b}.sgh .b{background:#dff1e5;color:#087b42}.sgh .m{color:var(--text-secondary)}
.green{color:#087b42}.red{color:#c52b2b}.purple{color:#50118c}
.tg{cursor:pointer;user-select:none}
.tg.shut .value,.tg.shut #pcrChg,.tg.shut #spotChg{display:none}
.tg.shut .ar{font-size:0}.tg.shut .ar::after{content:"▶";font-size:11px}
h2{font-size:18px;margin:4px 0 12px}
.tabs{display:flex;gap:8px;margin:10px 0;flex-wrap:wrap}
button{border:1px solid #d8d1e1;background:white;border-radius:22px;padding:9px 18px;font-weight:700}
button.active{background:#50118c;color:white;border-color:#50118c}
.summary{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.sum{border-radius:12px;padding:12px;background:#faf9fc}
.tag{font-size:9px;font-weight:700;line-height:1.15;white-space:normal;margin-top:2px;letter-spacing:0}
.tablewrap{overflow:auto}
table{border-collapse:collapse;width:100%;min-width:500px;font-size:13px}
th,td{padding:10px 7px;text-align:right;border-bottom:1px solid #eee}
th{color:#6f6878;font-weight:600}
th:nth-child(3),td:nth-child(3){text-align:center}
.pt th,.pt td{text-align:right}
.atm{background:#f1eaff;font-weight:700}
.status{font-size:12px;color:#6d6677;overflow-wrap:anywhere}
#alertBox{display:none;background:#fff3cd;border:1px solid #f0c36d;color:#664d03;border-radius:12px;padding:10px 12px;margin-bottom:12px;font-weight:700}
.alertrow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:13px}
.alertrow input{width:70px;padding:7px;border:1px solid #d8d1e1;border-radius:8px;font-size:14px}
.tf{flex-wrap:nowrap;gap:5px}
.tf button{flex:1 1 0;min-width:0;padding:8px 0;font-size:13px;white-space:nowrap;text-align:center}
.dayp h2{margin:2px 0 8px}
.dayp h2 .status{font-weight:400;font-size:11px}
.dayp .sum{padding:8px 12px}
.dayp .value{font-size:19px;margin-top:2px}
.pctsm{font-size:11px;font-weight:400;color:#716b7b}
.nt{min-width:0}
.nt th,.nt td{text-align:center!important;width:33.3%!important}
.tl{font-size:11px;margin-top:4px;line-height:1.35}
@media(min-width:650px){.metrics{grid-template-columns:repeat(4,1fr)}}
@media(max-width:480px){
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
  .tf{gap:3px}
  .tf button{padding:7px 0;font-size:11px}
  .dayp h2 .status{font-size:9px}
  .dayp .sum{padding:6px 8px}
  .dayp .value{font-size:15px}
  .pctsm{font-size:9px}
  .nt th,.nt td{font-size:10.5px;padding:3px 2px;letter-spacing:0;line-height:1.2}
  .nt th{font-size:9px}
  .tl{font-size:9.5px;margin-top:3px}
  button{padding:6px 13px;font-size:12px}
  .summary{gap:6px}
  .sum{padding:8px;border-radius:9px}
  .tag{font-size:7.5px;letter-spacing:-.2px}
  .tablewrap{overflow-x:hidden}
  table{width:100%;min-width:0;table-layout:fixed;font-size:9px}
  th,td{padding:6px 1px;font-size:9px;white-space:nowrap;letter-spacing:-.35px}
  th:nth-child(1),td:nth-child(1){width:21%}
  th:nth-child(2),td:nth-child(2){width:17%}
  th:nth-child(3),td:nth-child(3){width:24%}
  th:nth-child(4),td:nth-child(4){width:17%}
  th:nth-child(5),td:nth-child(5){width:21%}
  .pt th,.pt td{width:auto!important;text-align:right}
  .status{font-size:10px}
}
#pTod{background:#efeafb;border-color:#d9d0f0}
#pSw{background:#e7f4ec;border-color:#c9e4d3}
#pChg{background:#e8f1fb;border-color:#cddff2}
#pTod .sum,#pSw .sum,#pChg .sum{background:#ffffffaa}
#topPanel{background:#f3e9d4;border-color:#d9c9a8}
#topPanel .metric{background:#faf3e3;border-color:#e2d3b3}
#topPanel .tabs button:not(.active){background:#faf3e3;border-color:#d4c29c}
@media(max-width:480px){
  #topPanel .value{font-size:14px;margin-top:2px}
  #topPanel .label{font-size:8.5px}
  #topPanel .metric{padding:6px 8px}
  #topPanel .top .value{font-size:15px}
  #topPanel #spotChg,#topPanel #pcrChg{font-size:8.5px!important;margin-top:1px!important}
  #topPanel .tabs button{font-size:10.5px;padding:6px 12px}
}
.pu{flex-wrap:nowrap;gap:5px;margin:6px 0}
.pu button{flex:1 1 0;min-width:0;padding:7px 0;font-size:12px}
.pt{min-width:0}
.pt th,.pt td{text-align:center!important;padding:6px 2px;font-size:11px;width:auto!important}
.pt .tag{font-size:8px}
.pt .pctsm{display:block;font-size:9px}
#stPanel.col>*:not(#stTitle):not(#stColBtn){display:none!important}
body{background:#dcecf8}.card,#stPanel,#navBar{background:#f4f9fd}
</style>
</head>
<body>
<header><h1>📈 NIFTY Quick OI</h1><div class="sub">NIFTY 50 · Live data · auto refresh</div><div id="modeSw" style="display:flex;flex-wrap:nowrap;overflow-x:auto;gap:3px;margin-top:9px"><button id="mdN" onclick="setMode('nifty')">Nifty</button><button id="mdS" onclick="setMode('stocks')">Nifty Live</button><button id="mdI" onclick="setMode('cross')">Intraday</button><button id="mdM" onclick="setMode('min')">Minute</button><button id="mdE" onclick="setMode('ema')">EMA 200</button><button id="mdB" onclick="setMode('brk')">Breakout</button></div></header>
<div id="navBar"><button onclick="navGo('top')">Top</button><button onclick="navGo('sigPanel')">Signal</button><button onclick="navGo('pTod')">Today OI</button><button onclick="navGo('pSw')">Strike-wise</button><button onclick="navGo('pCan')">Candles</button><button onclick="navGo('pChg')">Change OI</button><button onclick="navGo('pStr')">Strikes</button><button onclick="navGo('pPvb')">Price/Vol</button></div>
<main id="niftyMain">
<div id="warnBox" style="display:none;background:#fde2e2;border:1px solid #e08a8a;color:#8a1c1c;border-radius:12px;padding:10px 12px;margin-bottom:12px;font-weight:700"></div>
<div id="alertBox"></div>
<section class="panel" id="topPanel">
<span id="expiry" style="display:none"></span><span id="atm" style="display:none"></span>
<div style="display:flex;gap:6px;align-items:flex-start;justify-content:space-between">
<div style="flex:0 0 auto"><div class="tabs" id="idxBar"></div>
<div class="tabs" id="expBar"></div></div>
<div style="flex:0 1 auto;min-width:0;max-width:56%;text-align:right;margin-top:6px"><div id="mood" style="padding:3px 8px;border-radius:8px;font-size:11px;line-height:1.3;display:none"></div><div id="bu" style="padding:3px 8px;border-radius:8px;font-size:11px;line-height:1.3;display:none;margin-top:4px"></div></div>
</div>
<div id="lvlLine" style="margin-top:4px;font-size:10.5px;line-height:1.4;text-align:right"></div>
<div class="metrics" style="margin-top:10px">
<div class="metric tg" id="m_spot" onclick="mTog('spot')"><div class="label">NIFTY 50 SPOT <span class="ar">▼</span></div><div class="value purple" id="spot">—</div><div class="label" id="spotChg" style="font-weight:700;margin-top:3px"></div></div>
<div class="metric tg" id="m_pcr" onclick="mTog('pcr')"><div class="label">PCR (TOTAL OI) <span class="ar">▼</span></div><div class="value purple" id="pcr">—</div><div class="label" id="pcrChg" style="font-weight:700;margin-top:3px"></div></div>
<div class="metric"><div class="label">TOTAL CALL OI</div><div class="value red" id="ce">—</div></div>
<div class="metric"><div class="label">TOTAL PUT OI</div><div class="value green" id="pe">—</div></div>
</div>
</section>
<section class="panel" id="sigPanel"><h2 onclick="sigTog()" style="cursor:pointer;user-select:none;display:flex;justify-content:space-between;align-items:center"><span>Signal <span class="status">(hint from the numbers, not advice)</span></span><span id="sigA" style="font-size:14px">▼</span></h2>
<div id="sigBox"><div class="status">Waiting for market data\u2026</div></div>
</section>
<section class="panel" id="pQuick"><div id="qkBox"></div></section>
<section class="panel dayp" id="pTod"><h2>Today's OI Change <span class="status">(+ added, − reduced · all strikes)</span></h2>
<div class="summary">
<div class="sum"><div class="label red">CALL OI ADDED / REDUCED</div><div class="value red"><span id="dayCe">—</span> <span class="pctsm" id="dayCePct"></span></div><div id="dayCeTop" class="red"></div></div>
<div class="sum"><div class="label green">PUT OI ADDED / REDUCED</div><div class="value green"><span id="dayPe">—</span> <span class="pctsm" id="dayPePct"></span></div><div id="dayPeTop" class="green"></div></div>
</div>
</section>
<section class="panel dayp" id="pSw"><h2 id="swH" onclick="swTog()" style="cursor:pointer;user-select:none;display:flex;justify-content:space-between;align-items:center"><span>Strike-wise OI Change <span class="status">(<span id="swW">today</span> · 2 below, ATM, 2 above)</span></span><span id="swA" style="font-size:14px">▼</span></h2>
<div class="tablewrap" id="swB"><div class="tabs tf" id="swTabs"><button data-w="2" class="active">2m</button><button data-w="5">5m</button><button data-w="15">15m</button><button data-w="30">30m</button><button data-w="60">1h</button><button data-w="120">2h</button><button data-w="day">Day</button></div><div id="nearGrid"><div class="status">—</div></div></div>
</section>
<section class="panel" id="pCan"><h2>Live Candles <span class="status">(spot)</span></h2>
<div class="tabs tf" id="cTf"><button data-m="1" class="active" onclick="pickC(1)">1m</button><button data-m="5" onclick="pickC(5)">5m</button><button data-m="15" onclick="pickC(15)">15m</button><button data-m="60" onclick="pickC(60)">1h</button><button data-m="120" onclick="pickC(120)">2h</button><button data-m="1440" onclick="pickC(1440)">1d</button></div>
<div id="candleChart"></div>
<div id="macdChart"></div>
</section>
<section class="panel" id="pChg"><h2>Change in Open Interest</h2>
<div class="tabs tf">
<button data-t="2" class="active" onclick="choose(2)">2m</button>
<button data-t="3" onclick="choose(3)">3m</button>
<button data-t="5" onclick="choose(5)">5m</button>
<button data-t="15" onclick="choose(15)">15m</button>
<button data-t="30" onclick="choose(30)">30m</button>
<button data-t="60" onclick="choose(60)">1h</button>
<button data-t="120" onclick="choose(120)">2h</button>
<button data-t="day" onclick="choose('day')">Day</button>
</div>
<div class="summary">
<div class="sum"><div class="label red">CALL OI CHANGE (ALL STRIKES)</div><div class="value red" id="callDelta">—</div></div>
<div class="sum"><div class="label green">PUT OI CHANGE (ALL STRIKES)</div><div class="value green" id="putDelta">—</div></div>
</div></section>
<section class="panel" id="pStr"><h2>Strikes (5 below ATM to 6 above)</h2>
<div class="status" style="margin-bottom:6px">Max Pain: <b id="maxPain">—</b> · <span class="red">Resistance</span> = high Call OI at/above ATM · <span class="green">Support</span> = high Put OI at/below ATM</div>
<div class="tablewrap"><table><thead><tr>
<th>CE OI</th><th>CE Δ OI</th><th>STRIKE</th><th>PE Δ OI</th><th>PE OI</th>
</tr></thead><tbody id="rows"><tr><td colspan="5">Waiting for data…</td></tr></tbody></table></div>
</section>
<section class="panel" id="pPvb"><h2>Price · Volume · Build-up <span class="status" id="puLab">(vs previous close)</span></h2>
<div class="tabs pu" id="puTabs"><button data-p="2">2m</button><button data-p="5">5m</button><button data-p="15">15m</button><button data-p="30">30m</button><button data-p="60">1h</button><button data-p="120">2h</button><button data-p="day">Day</button></div>
<div id="priceMsg" class="status"></div>
<div class="status" style="margin-bottom:4px">Long Build-up = price↑ OI↑ · Short Build-up = price↓ OI↑ · Short Covering = price↑ OI↓ · Long Unwinding = price↓ OI↓. Indicative only.</div>
<div class="tablewrap"><table class="pt"><thead id="priceHead"></thead><tbody id="priceBody"></tbody></table></div>
</section>
<section class="panel" style="display:none"><h2>OI by Strike (ATM ± 7)</h2>
<div id="barChart"></div>
<div class="status"><span class="red">■ Call OI</span> &nbsp; <span class="green">■ Put OI</span></div>
</section>
<section class="panel" id="oldAlert" style="display:none"><h2>Alert</h2>
<div class="alertrow">
<span>Warn when Call or Put OI change in last</span>
<select id="alertMin" style="padding:7px;border:1px solid #d8d1e1;border-radius:8px;font-size:14px"><option value="2">2 min</option><option value="3">3 min</option><option value="5" selected>5 min</option><option value="10">10 min</option><option value="15">15 min</option><option value="30">30 min</option><option value="60">1 hour</option></select>
<span>is ≥</span>
<input id="alertTh" type="number" min="0" step="1" value="5">
<span>lakh</span>
<button id="notifyBtn" onclick="enableNotify()">Enable notifications</button>
</div>
<div class="alertrow" style="margin-top:10px">
<label style="display:flex;align-items:center;gap:6px"><input id="buOn" type="checkbox" checked> Alert on <b>Long Build-up</b> (price↑ + OI↑) in last</label>
<select id="buMin" style="padding:7px;border:1px solid #d8d1e1;border-radius:8px;font-size:14px"><option value="2">2 min</option><option value="3" selected>3 min</option><option value="5">5 min</option><option value="10">10 min</option><option value="15">15 min</option></select>
<span>OI added ≥</span>
<input id="buTh" type="number" min="0" step="10" value="100" style="width:80px">
<span>thousand</span>
</div>
<div id="buBox" style="display:none;background:#e1f5e8;border:1px solid #9fd3b1;color:#0b6b38;border-radius:12px;padding:8px 12px;margin-top:8px;font-weight:700;font-size:13px;line-height:1.5"></div>
<div class="status" style="margin-top:6px">Works only while this page is open on your phone. It is not a background push alert.</div>
</section>
<section class="panel status" id="status">Connecting to SAHI…</section>
<div class="status" style="padding:4px 2px">OI data is informational, not a trading recommendation. Changes are calculated from snapshots collected by this service.</div>
</main>
<section id="stocksMain">
<section class="panel" id="pHeat"><h2>Nifty 50 Heatmap <span class="status">(by % change)</span> <span class="status" id="heatTs" style="float:right;font-weight:400"></span></h2>
<div id="heatBar"></div>
<div id="heatGrid" style="display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:3px;margin-top:8px"></div>
<div id="heatDet"></div>
<div id="heatMv"></div>
</section>
<div class="panel" id="stPanel" style="padding:10px;position:relative">
<button id="stColBtn" onclick="stColTog()" style="display:none;position:absolute;right:10px;top:8px;border:1px solid #d3c8e6;background:#f4effb;color:#4a1d8c;border-radius:14px;padding:3px 12px;font-size:12px;font-weight:700"></button>
<div id="stTitle" style="font-size:16px;font-weight:700;margin-bottom:6px">Stocks <span class="status">Nifty 50</span></div>
<div id="stBar"></div>
<div id="stTf" style="display:none;gap:6px;margin:8px 0 0"></div>
<div id="stFt" style="display:flex;gap:6px;overflow-x:auto;white-space:nowrap;margin:8px 0 6px"></div>
<div id="stDyw" style="display:none;gap:6px;margin-bottom:6px;font-size:12px;color:#6f6878;align-items:center">Crossed in last <span id="stDy" style="display:flex;gap:4px"></span></div>
<div id="stHdr" style="display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:4px;font-size:11px;color:#6f6878;padding:0 6px 4px"><span>Stock</span><span style="text-align:right">Price</span><span style="text-align:right">Day range</span></div>
<div id="stRows"></div>
<div id="stDet"></div>
<div id="stNote" class="status" style="margin-top:8px"></div>
<div id="stBt"></div>
</div>
</section>
<script>
function mTog(k){var e=document.getElementById('m_'+k);e.classList.toggle('shut');try{localStorage.setItem('m_'+k,e.classList.contains('shut')?'0':'1')}catch(x){}}
try{['spot','pcr'].forEach(function(k){if(localStorage.getItem('m_'+k)==='0')document.addEventListener('DOMContentLoaded',function(){document.getElementById('m_'+k).classList.add('shut')})})}catch(e){}
function swTog(){var b=document.getElementById('swB'),a=document.getElementById('swA'),h=b.style.display==='none';b.style.display=h?'':'none';a.textContent=h?'▼':'▶';try{localStorage.setItem('swOpen',h?'1':'0')}catch(e){}}
try{if(localStorage.getItem('swOpen')==='0'){document.addEventListener('DOMContentLoaded',swTog)}}catch(e){}

let tf=2,latest=null,sel=null,lastAlert=0,idx='NIFTY';
const expList=()=>((latest&&latest.expiries)||[]).filter(e=>(e.idx||'NIFTY')===idx);
function pickIdx(n){idx=n;sel=null;barSel=null;render();}
try{sel=localStorage.getItem('exp');}catch(e){}
const fmt=v=>v==null?'—':Number(v).toLocaleString('en-IN',{maximumFractionDigits:2});
const sh=v=>{const a=Math.abs(v);return a>=1e7?(a/1e7).toFixed(2)+'Cr':(a>=1e5?(a/1e5).toFixed(1)+'L':fmt(a));};
const bn=(g,side,w)=>{if(!g||!g[w])return '<div class="sgcard">\u2014</div>';const a=g[w],iu=side==='ce'?0:2,idn=side==='ce'?1:3,up=a[iu],dn=a[idn],net=up+dn;
 const cu=side==='ce'?'red':'green',cd2=side==='ce'?'green':'red',cn=net>0?cu:(net<0?cd2:'');
 return '<div class="sgcard"><div class="sgup"><span class="'+cu+'">'+(up?'+'+sh(up):'0')+'</span> \u00b7 <span class="'+cd2+'">'+(dn?'\u2212'+sh(dn):'0')+'</span></div><div class="sgnet '+cn+'">'+(net===0?'0':(net>0?'\u25B2 +':'\u25BC \u2212')+sh(net))+'</div></div>';};
const arw=v=>v>0?'\u25B2 ':(v<0?'\u25BC ':'');
const signed=v=>v==null?'—':(v>0?'+':'')+fmt(v);
const pct=v=>v==null?'':'('+(v>0?'+':'')+Number(v).toFixed(2)+'%)';
const tagHtml=r=>(r.tags||[]).map(t=>'<div class="tag '+(t.side==='R'?'red':'green')+'">'+t.grade+' '+(t.side==='R'?'Resistance':'Support')+'</div>').join('');
const grossLine=(g,k)=>{if(!g)return '';const ad=g[k+'_add'],rd=g[k+'_red'],f0=v=>v?lk(v):'0';const ca=k==='ce'?'red':'green',cr=k==='ce'?'green':'red';
 return '<div class="tl" style="font-weight:500"><span class="'+ca+'">\u25B2 Added '+f0(ad)+'</span> &nbsp; <span class="'+cr+'">\u25BC Reduced '+f0(rd)+'</span></div>';};
const lk=v=>{const a=Math.abs(v);return (v>0?'+':'−')+(a>=1e7?(a/1e7).toFixed(2)+'Cr':(a/1e5).toFixed(1)+'L');};
const topLine=(arr,label,cls)=>(arr&&arr.length)?'<div class="tl '+(cls||'')+'"><b>'+label+'</b> '+arr.map(x=>fmt(x.strike)+' '+lk(x.d)).join(' · ')+'</div>':'';
const setText=(id,t)=>{document.getElementById(id).textContent=t;};
const hhmm=ms=>new Date(ms).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'});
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
const ccl=v=>(v==null||v===0)?'':(v>0?'red':'green'),pcl=v=>(v==null||v===0)?'':(v>0?'green':'red');
function tk(){return tf==='day'?'day':tf+'m';}
function choose(t){
 tf=t;
 document.querySelectorAll('button[data-t]').forEach(b=>b.classList.toggle('active',String(b.dataset.t)===String(t)));
 render();
}
function pickExp(k){
 sel=k;
 try{localStorage.setItem('exp',k);}catch(e){}
 render();
}
function openExp(list){
 let o=document.getElementById('expSheet');if(o)o.remove();
 o=document.createElement('div');o.id='expSheet';
 o.style.cssText='position:fixed;inset:0;background:#0007;z-index:50;display:flex;align-items:flex-end';
 const box=document.createElement('div');
 box.style.cssText='background:#fff;width:100%;border-radius:18px 18px 0 0;padding:14px 16px 22px;max-height:75vh;overflow:auto';
 box.innerHTML='<div style="font-size:17px;font-weight:700;margin-bottom:6px">Select expiry date</div>'+list.map(e=>'<div data-k="'+String(e.key).replace(/"/g,'')+'" style="display:flex;align-items:center;gap:12px;padding:12px 2px;border-bottom:1px solid #eee;font-size:15px;cursor:pointer"><span style="width:18px;height:18px;border-radius:50%;border:2px solid #0a8f6a;display:inline-block;'+(e.key===sel?'background:radial-gradient(#0a8f6a 45%,#fff 50%)':'')+'"></span>'+fmtExpiry(e.raw)+'</div>').join('');
 o.appendChild(box);document.body.appendChild(o);
 o.onclick=ev=>{if(ev.target===o)o.remove();};
 box.querySelectorAll('[data-k]').forEach((r,i)=>{r.onclick=()=>{o.remove();pickExp(list[i].key);};});
}
function curData(){
 if(!latest||!latest.data)return null;
 const list=expList();
 if(!sel||!latest.data[sel]||!list.some(e=>e.key===sel)) sel=list.length?list[0].key:null;
 return sel?latest.data[sel]:null;
}
let barSel=null;
function pickBar(k){barSel=(barSel===k)?null:k;render();}
function barTip(rows){
 if(barSel==null)return '<div class="status">Tap a strike to see its OI details.</div>';
 const r=rows.find(x=>x.strike===barSel);if(!r)return '';
 const t=tk(),lab=t==='day'?'since 09:15':(tf>=60?(tf/60)+' hr':tf+' min');
 const cc=v=>(v==null||v===0)?'':(v>0?'red':'green'),pc=v=>(v==null||v===0)?'':(v>0?'green':'red');
 const ro=(a,b,c)=>'<div style="display:flex;justify-content:space-between;padding:3px 0"><span>'+a+'</span><b class="'+c+'">'+b+'</b></div>';
 return '<div style="background:#faf9fc;border:1px solid #e7e2ed;border-radius:12px;padding:8px 12px;font-size:12px"><div style="font-weight:700;margin-bottom:3px">Strike '+fmt(r.strike)+'</div>'+ro('Call OI now',fmt(r.ce),'red')+ro('Call OI change ('+lab+')',signed(r['ce_'+t]),cc(r['ce_'+t]))+ro('Call OI vs prev day',signed(r.ce_pd),cc(r.ce_pd))+'<div style="height:6px"></div>'+ro('Put OI now',fmt(r.pe),'green')+ro('Put OI change ('+lab+')',signed(r['pe_'+t]),pc(r['pe_'+t]))+ro('Put OI vs prev day',signed(r.pe_pd),pc(r.pe_pd))+'</div>';
}
function barChart(rows,atm){
 if(!rows||!rows.length)return '<div class="status">No data</div>';
 const W=340,H=170,pl=4,pb=22,pt=8,n=rows.length;
 const max=Math.max(...rows.map(r=>Math.max(r.ce,r.pe)),1);
 const gw=(W-pl*2)/n,bw=gw*0.38,area=H-pb-pt;
 const ai=Math.max(0,rows.findIndex(r=>r.strike===atm));
 let s='<svg viewBox="0 0 '+W+' '+H+'" width="100%" role="img">';
 rows.forEach((r,i)=>{
  const x=pl+i*gw,hc=(r.ce/max)*area,hp=(r.pe/max)*area;
  if(r.strike===barSel)s+='<rect x="'+x+'" y="0" width="'+gw+'" height="'+(H-pb+2)+'" fill="#50118c" opacity=".12"/>';
  s+='<rect x="'+(x+gw*0.08)+'" y="'+(H-pb-hc)+'" width="'+bw+'" height="'+hc+'" fill="#c52b2b"/>';
  s+='<rect x="'+(x+gw*0.08+bw+1)+'" y="'+(H-pb-hp)+'" width="'+bw+'" height="'+hp+'" fill="#087b42"/>';
  s+='<rect x="'+x+'" y="0" width="'+gw+'" height="'+H+'" fill="transparent" onclick="pickBar('+r.strike+')" style="cursor:pointer"/>';
  if((i-ai)%2===0){
   const isAtm=r.strike===atm;
   s+='<text x="'+(x+gw/2)+'" y="'+(H-8)+'" font-size="7.5" text-anchor="middle" fill="'+(isAtm?'#50118c':'#6f6878')+'" font-weight="'+(isAtm?700:400)+'">'+r.strike+'</text>';
  }
 });
 return s+'</svg>';
}
function lineChart(pts){
 if(!pts||pts.length<2)return '<div class="status">Collecting data… (needs a few minutes)</div>';
 const W=340,H=130,pl=34,pr=6,pt=8,pb=20;
 const ys=pts.map(p=>p[1]);
 let lo=Math.min(...ys),hi=Math.max(...ys);
 if(hi-lo<0.02){const m=(hi+lo)/2;lo=m-0.01;hi=m+0.01;}
 const x=i=>pl+(W-pl-pr)*i/(pts.length-1);
 const y=v=>pt+(H-pt-pb)*(1-(v-lo)/(hi-lo));
 const path=pts.map((p,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(p[1]).toFixed(1)).join(' ');
 const k=2/24;let e=pts[0][1];const ev=pts.map((p,i)=>{e=i?p[1]*k+e*(1-k):p[1];return e;});
 const hasV=pts.every(p=>p[2]!=null&&p[2]>0);let cw=0,cs=0;
 const vv=pts.map((p,i)=>{const w=hasV?(i?Math.max(0,p[2]-pts[i-1][2]):0):1;cw+=w;cs+=w*p[1];return cw>0?cs/cw:p[1];});
 const ln=a=>a.map((v,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(Math.min(hi,Math.max(lo,v))).toFixed(1)).join(' ');
 const em=ln(ev),vw=ln(vv);
 return '<svg viewBox="0 0 '+W+' '+H+'" width="100%" role="img">'+
  '<path d="'+path+'" fill="none" stroke="#50118c" stroke-width="1.8"/>'+
  (vw?'<path d="'+vw+'" fill="none" stroke="#e08a00" stroke-width="1.3" stroke-dasharray="4 2"/>':'')+
  '<path d="'+em+'" fill="none" stroke="#0a8f5a" stroke-width="1.3"/>'+
  '<text x="'+(W-pr)+'" y="'+(pt+8)+'" font-size="8" text-anchor="end"><tspan fill="#50118c">PCR</tspan> <tspan fill="#0a8f5a">EMA23</tspan>'+(vw?' <tspan fill="#e08a00">VWAP</tspan>':'')+'</text>'+
  '<text x="2" y="'+(pt+8)+'" font-size="8" fill="#6f6878">'+hi.toFixed(2)+'</text>'+
  '<text x="2" y="'+(H-pb)+'" font-size="8" fill="#6f6878">'+lo.toFixed(2)+'</text>'+
  '<text x="'+pl+'" y="'+(H-6)+'" font-size="8" fill="#6f6878">'+hhmm(pts[0][0])+'</text>'+
  '<text x="'+(W-pr)+'" y="'+(H-6)+'" font-size="8" text-anchor="end" fill="#6f6878">'+hhmm(pts[pts.length-1][0])+'</text>'+
  '</svg>';
}
let liveSpot=null;
function applyLive(){
 if(!liveSpot)return;
 setText('spot',fmt(liveSpot.spot));
 const d=liveSpot.diff,se=document.getElementById('spotChg'),sp=document.getElementById('spot');
 sp.className='value '+(d>0?'green':(d<0?'red':'purple'));
 if(d!=null){const sg=d>0?'+':'';se.className='label '+(d>0?'green':(d<0?'red':''));se.textContent=sg+d.toFixed(1)+(liveSpot.pct==null?'':' ('+sg+liveSpot.pct.toFixed(2)+'%)');}
}
async function fastSpot(){
 try{const r=await fetch('/spot',{cache:'no-store'});if(!r.ok)return;const j=await r.json();
  if(!j.spot||Date.now()/1000-j.ts>15){liveSpot=null;return;}
  liveSpot={spot:j.spot,diff:j.diff,pct:j.pct,t:Date.now()};applyLive();}catch(e){}
}
setInterval(fastSpot,1500);
let swT='2';
function setupSw(){document.querySelectorAll('#swTabs button').forEach(function(b){b.onclick=function(){swT=b.getAttribute('data-w');document.querySelectorAll('#swTabs button').forEach(function(x){x.className=(x===b)?'active':'';});if(latest)render();};});}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',setupSw);else setupSw();
let cM=1,cBusy=false,cLast=0;
function pickC(m){cM=m;document.querySelectorAll('#cTf button').forEach(b=>b.classList.toggle('active',+b.dataset.m===m));cLast=0;renderCandles();}
function cvFmt(v){return v>=1e7?(v/1e7).toFixed(2)+'Cr':v>=1e5?(v/1e5).toFixed(1)+'L':v>=1e3?(v/1e3).toFixed(0)+'K':String(Math.round(v));}
function cvLots(v,lot){const l=v/(lot||1);return l>=1000?(l/1000).toFixed(1)+'k':String(Math.round(l));}
function cvLine(j,i){const v=(j.v||[])[i],c=(j.c||[])[i];if(!v||!c)return '';const lot=j.lot||1,pc=v[0]>0?(v[1]/v[0]).toFixed(2):'—';
 return '<span style="font-weight:700">'+hhmm(c[0])+'</span> · <span style="color:#c52b2b;font-weight:700">Call '+cvFmt(v[0])+' ('+Math.round(v[0]/lot).toLocaleString('en-IN')+' lots)</span> · <span style="color:#087b42;font-weight:700">Put '+cvFmt(v[1])+' ('+Math.round(v[1]/lot).toLocaleString('en-IN')+' lots)</span> · P/C '+pc;}
function cvShow(i){const j=window.cJ,e=document.getElementById('cvInfo');if(!j||!j.v||!j.v[i])return;window.cvSel=j.v.length-1-i;if(e)e.innerHTML=cvLine(j,i);const hl=document.querySelectorAll('.cvhl');hl.forEach(function(r){r.setAttribute('stroke-opacity',r.getAttribute('data-i')==String(i)?'1':'0');});}
function cvStrip(j,cs,W,pl,pr,bw,off){
 const vs=j.v||[],lot=j.lot||1;let mx=0;vs.forEach(a=>{mx=Math.max(mx,a[0]||0,a[1]||0);});
 if(!mx)return '<div class="status" style="margin-top:4px">Call / Put volume: collecting (builds while the server is running).</div>';
 const PH=130,Z=PH/2,bh=Z-22,w=Math.max(2,bw*0.72);let g='',hl='';
 let si=window.cvSel!=null?vs.length-1-window.cvSel:vs.length-1;if(si<0||si>=vs.length)si=vs.length-1;
 vs.forEach((a,i)=>{const x=pl+bw*(i+off)+bw/2,hc=(a[0]||0)/mx*bh,hp=(a[1]||0)/mx*bh;
  g+='<rect x="'+(x-w/2).toFixed(1)+'" y="'+(Z-hc).toFixed(1)+'" width="'+w.toFixed(1)+'" height="'+hc.toFixed(1)+'" fill="#c52b2b"/>'+
     '<rect x="'+(x-w/2).toFixed(1)+'" y="'+Z+'" width="'+w.toFixed(1)+'" height="'+hp.toFixed(1)+'" fill="#087b42"/>';
  if(a[0]>0)g+='<text transform="translate('+(x+2.6).toFixed(1)+','+(Z-hc-2).toFixed(1)+') rotate(-90)" font-size="7" font-weight="700" fill="#c52b2b">'+cvLots(a[0],lot)+'</text>';
  if(a[1]>0)g+='<text transform="translate('+(x+2.6).toFixed(1)+','+(Z+hp+2).toFixed(1)+') rotate(-90)" text-anchor="end" font-size="7" font-weight="700" fill="#087b42">'+cvLots(a[1],lot)+'</text>';
  hl+='<rect class="cvhl" data-i="'+i+'" x="'+(x-bw/2+0.5).toFixed(1)+'" y="0" width="'+(bw-1).toFixed(1)+'" height="'+PH+'" fill="none" stroke="#7a3bd1" stroke-width="1" stroke-dasharray="3 2" stroke-opacity="'+(i===si?1:0)+'"/>'+
     '<rect x="'+(x-bw/2).toFixed(1)+'" y="0" width="'+bw.toFixed(1)+'" height="'+PH+'" fill="transparent" onclick="cvShow('+i+')"/>';});
 return '<div class="status" style="margin-top:4px"><b>Volume in lots</b> <span style="color:#c52b2b">■ Call</span> <span style="color:#087b42">■ Put</span> <span style="color:#6f6878">(k = 1000 lots · tap a candle)</span></div>'+
  '<svg viewBox="0 0 '+W+' '+PH+'" width="100%"><line x1="'+pl+'" x2="'+(W-pr)+'" y1="'+Z+'" y2="'+Z+'" stroke="#c9c9c9"/>'+g+hl+
  '<text x="'+(W-pr+4)+'" y="12" font-size="10" fill="#6f6878">Call</text><text x="'+(W-pr+4)+'" y="'+(PH-4)+'" font-size="10" fill="#6f6878">Put</text></svg><div class="status" id="cvInfo" style="min-height:14px">'+cvLine(j,si)+'</div>';
}
async function renderCandles(){
 const el=document.getElementById('candleChart'),mc=document.getElementById('macdChart');if(!el||cBusy)return;
 if(Date.now()-cLast<4000)return;cBusy=true;cLast=Date.now();
 try{
  const r=await fetch('/candles?m='+cM,{cache:'no-store'});if(!r.ok){cBusy=false;return;}
  const j=await r.json();const NC=20;['c','v','vwap','macd','sig','hist'].forEach(function(k){if(j[k])j[k]=j[k].slice(-NC);});const cs=j.c||[];window.cJ=j;try{if(window.stMode==='intra')qkDraw();}catch(x){}
  if(cs.length<2){el.innerHTML='<div class="status">Collecting data… candles build while the server is running.</div>';mc.innerHTML='';cBusy=false;return;}
  const W=340,H=240,pl=6,pr=52,pt=8,pb=20,vw=j.vwap||[];
  let lo=Math.min(...cs.map(c=>c[3])),hi=Math.max(...cs.map(c=>c[2]));
  if(hi-lo<1){hi+=0.5;lo-=0.5;}
  {const pd=(hi-lo)*0.06;hi+=pd;lo-=pd;}
  const y=v=>pt+(H-pt-pb)*(1-(v-lo)/(hi-lo)),SL=Math.max(cs.length,20),off=SL-cs.length,bw=(W-pl-pr)/SL,w=Math.max(2,bw*0.72);
  let g='',pts=[];
  cs.forEach((c,i)=>{const x=pl+bw*(i+off)+bw/2,up=c[4]>=c[1],col=up?'#087b42':'#c52b2b',yo=y(c[1]),yc=y(c[4]);
   g+='<line x1="'+x.toFixed(1)+'" x2="'+x.toFixed(1)+'" y1="'+y(c[2]).toFixed(1)+'" y2="'+y(c[3]).toFixed(1)+'" stroke="'+col+'"/>'+
      '<rect x="'+(x-w/2).toFixed(1)+'" y="'+Math.min(yo,yc).toFixed(1)+'" width="'+w.toFixed(1)+'" height="'+Math.max(1,Math.abs(yo-yc)).toFixed(1)+'" fill="'+col+'"/>';
   if(vw[i]!=null&&vw[i]>=lo&&vw[i]<=hi)pts.push(x.toFixed(1)+','+y(vw[i]).toFixed(1));});
  const last=cs[cs.length-1],lv=vw[vw.length-1];
  let ax='';for(let k=0;k<=4;k++){const pv=lo+(hi-lo)*k/4,yy=y(pv);ax+='<line x1="'+pl+'" x2="'+(W-pr)+'" y1="'+yy.toFixed(1)+'" y2="'+yy.toFixed(1)+'" stroke="#eceff1"/><text x="'+(W-pr+4)+'" y="'+(yy+3).toFixed(1)+'" font-size="9" fill="#6f6878">'+pv.toFixed(1)+'</text>';}
  const lcol=last[4]>=last[1]?'#087b42':'#c52b2b',ly=y(last[4]);
  const tag='<line x1="'+pl+'" x2="'+(W-pr)+'" y1="'+ly.toFixed(1)+'" y2="'+ly.toFixed(1)+'" stroke="'+lcol+'" stroke-dasharray="3 3" stroke-width="0.8"/><rect x="'+(W-pr+1)+'" y="'+(ly-8).toFixed(1)+'" width="'+(pr-2)+'" height="16" rx="3" fill="'+lcol+'"/><text x="'+(W-pr/2).toFixed(1)+'" y="'+(ly+3.5).toFixed(1)+'" font-size="9.5" font-weight="700" text-anchor="middle" fill="#fff">'+last[4].toFixed(1)+'</text>';
  let sc=0,sp=0;(j.v||[]).forEach(function(q){sc+=q[0]||0;sp+=q[1]||0;});
  const st=sc+sp,cpb=st>0?'<div style="display:flex;height:20px;border-radius:4px;overflow:hidden;font-size:11px;font-weight:700;color:#fff;margin:4px 0"><div style="background:#c52b2b;width:'+(sc/st*100).toFixed(1)+'%;padding:2px 6px;white-space:nowrap;overflow:hidden">C '+cvFmt(sc)+' '+Math.round(sc/st*100)+'%</div><div style="background:#087b42;flex:1;padding:2px 6px;text-align:right;white-space:nowrap;overflow:hidden">P '+cvFmt(sp)+' '+Math.round(sp/st*100)+'%</div></div>':'';
  el.innerHTML=cpb+cvStrip(j,cs,W,pl,pr,bw,off)+'<svg viewBox="0 0 '+W+' '+H+'" width="100%">'+ax+g+(pts.length>1?'<polyline points="'+pts.join(' ')+'" fill="none" stroke="#7a3bd1" stroke-width="1.8"/>':'')+tag+
   '<text x="'+pl+'" y="'+(H-6)+'" font-size="8" fill="#6f6878">'+hhmm(cs[0][0])+'</text><text x="'+(W-pr)+'" y="'+(H-6)+'" font-size="8" text-anchor="end" fill="#6f6878">'+hhmm(last[0])+'</text></svg>'+

   '<div class="status">O '+last[1].toFixed(1)+' · H '+last[2].toFixed(1)+' · L '+last[3].toFixed(1)+' · C '+last[4].toFixed(1)+(lv!=null?' · <span style="color:#7a3bd1;font-weight:700">VWAP '+lv.toFixed(1)+'</span>':'')+'</div>';
  const mm=j.macd||[],sg=j.sig||[],hs=j.hist||[];
  if(hs.filter(v=>v!=null).length<2){mc.innerHTML='<div class="status" style="margin-top:6px"><b>MACD</b> (12, 26, 9) — collecting: needs at least 3 candles, now '+(j.n||0)+'.</div>';cBusy=false;return;}
  const MH=110,mp=6,mr=62,ww=(W-pl+34-mr)/SL;
  let mx=0;mm.concat(sg,hs).forEach(v=>{if(v!=null)mx=Math.max(mx,Math.abs(v));});if(mx<0.5)mx=0.5;mx*=1.1;
  const ym=v=>MH/2-(v/mx)*(MH/2-mp),x0=6;
  let hb='',pm=[],ps=[],prev=null;
  cs.forEach((c,i)=>{const x=x0+ww*(i+off),h=hs[i];
   if(h!=null){const grow=prev==null||Math.abs(h)>=Math.abs(prev)||(h>0)!==(prev>0);
    const col=h>=0?(grow?'#26a69a':'#b2dfdb'):(grow?'#ef2e6b':'#f9c9d4'),y1=ym(Math.max(h,0)),y2=ym(Math.min(h,0));
    hb+='<rect x="'+x.toFixed(1)+'" y="'+y1.toFixed(1)+'" width="'+Math.max(1.5,ww*0.8).toFixed(1)+'" height="'+Math.max(1,y2-y1).toFixed(1)+'" fill="'+col+'"/>';prev=h;}
   if(mm[i]!=null)pm.push((x+ww*0.4).toFixed(1)+','+ym(mm[i]).toFixed(1));
   if(sg[i]!=null)ps.push((x+ww*0.4).toFixed(1)+','+ym(sg[i]).toFixed(1));});
  const lh=hs[hs.length-1],lc=lh>=0?'#26a69a':'#ef2e6b',lx=W+34-mr+10;
  mc.innerHTML='<div class="status" style="margin-top:8px"><b>MACD</b> (12, 26, 9)</div><svg viewBox="0 0 '+(W+34)+' '+MH+'" width="100%">'+
   '<line x1="0" x2="'+(W+34-mr)+'" y1="'+(MH/2)+'" y2="'+(MH/2)+'" stroke="#e3e3e3"/>'+hb+
   (pm.length>1?'<polyline points="'+pm.join(' ')+'" fill="none" stroke="#2962ff" stroke-width="1.8"/>':'')+
   (ps.length>1?'<polyline points="'+ps.join(' ')+'" fill="none" stroke="#111" stroke-width="1.8"/>':'')+
   '<text x="'+lx+'" y="10" font-size="8" fill="#6f6878">'+mx.toFixed(0)+'</text><text x="'+lx+'" y="'+(MH-2)+'" font-size="8" fill="#6f6878">-'+mx.toFixed(0)+'</text>'+
   '<rect x="'+lx+'" y="'+(MH/2-11)+'" width="52" height="22" rx="4" fill="'+lc+'"/><text x="'+(lx+26)+'" y="'+(MH/2+4)+'" font-size="11" font-weight="700" text-anchor="middle" fill="#fff">'+(lh>=0?'+':'')+lh.toFixed(2)+'</text></svg>';
 }catch(e){}
 cBusy=false;
}
let puT='2';
function pkey(){return puT==='day'?'day':(puT+'m');}
function legMetrics(r,s){
 const l=r[s+'_ltp'];
 if(l==null||!l)return null;
 if(puT==='prev'){
  const pc=r[s+'_pc'],po=r[s+'_poi'];
  if(!pc||po==null)return {pchg:null,oichg:null,pct:null};
  return {pchg:l-pc,oichg:r[s+'_oi']-po,pct:(l-pc)/pc*100};
 }
 const k=pkey(),pchg=r[s+'_p'+k],oichg=r[s+'_'+k];
 if(pchg==null||oichg==null)return {pchg:null,oichg:null,pct:null};
 const base=l-pchg;
 return {pchg:pchg,oichg:oichg,pct:base?pchg/base*100:null};
}
function bu(m){
 if(!m||m.pchg==null||m.oichg==null)return null;
 const pu=m.pchg>0,pd=m.pchg<0,ou=m.oichg>0,od=m.oichg<0;
 if(pu&&ou)return ['Long Build-up','green'];
 if(pd&&ou)return ['Short Build-up','red'];
 if(pu&&od)return ['Short Covering','green'];
 if(pd&&od)return ['Long Unwinding','red'];
 return null;
}
function legCells(r,s){
 const l=r[s+'_ltp'],v=r[s+'_vol'],bq=r[s+'_bq'],aq=r[s+'_aq'];
 const m=legMetrics(r,s),pct=m?m.pct:null;
 const cl=pct==null||pct===0?'':(pct>0?'green':'red');
 const b=bu(m);
 let ba='';
 if(bq!=null&&aq!=null&&(bq||aq))ba='<div class="tag '+(bq>aq?'green':'red')+'">'+(bq>aq?'Buyers more':'Sellers more')+'</div>';
 const ltpC='<td class="'+cl+'">'+(l==null?'—':l.toFixed(2))+(pct==null?'':'<div class="pctsm '+cl+'">'+(pct>0?'+':'')+pct.toFixed(1)+'%</div>')+(b?'<div class="tag '+b[1]+'">'+b[0]+'</div>':'')+'</td>';
 const volC='<td>'+fmt(v)+ba+'</td>';
 return s==='ce'?[volC,ltpC]:[ltpC,volC];
}
function pickPu(t){puT=t;render();}
function renderPrice(cd){
 document.querySelectorAll('#puTabs button').forEach(b=>{b.className=(b.getAttribute('data-p')===puT)?'active':'';b.onclick=()=>pickPu(b.getAttribute('data-p'));});
 const lab={prev:'(vs previous close)',day:'(since 09:15)'}[puT]||('(last '+(puT>=60?(puT/60)+' hr':puT+' min')+')');
 setText('puLab',lab);
 const rows=cd.rows||[];
 const head=document.getElementById('priceHead'),body=document.getElementById('priceBody');
 if(!rows.some(r=>r.ce_ltp!=null||r.pe_ltp!=null||r.ce_vol!=null||r.pe_vol!=null)){
  head.innerHTML='';body.innerHTML='';
  setText('priceMsg','SAHI response did not include price or volume.');
  return;
 }
 setText('priceMsg','');
 head.innerHTML='<tr><th>CE Vol</th><th>CE LTP</th><th>STRIKE</th><th>PE LTP</th><th>PE Vol</th></tr>';
 body.innerHTML=rows.map(r=>{const c=legCells(r,'ce'),p=legCells(r,'pe');return '<tr class="'+(r.is_atm?'atm':'')+'">'+c[0]+c[1]+'<td>'+fmt(r.strike)+'</td>'+p[0]+p[1]+'</tr>';}).join('');
}
function buRender(cd){
 const b=document.getElementById('bu');if(!b)return;
 const day=cd.day,sc=cd.spot_chg;
 if(!day||day.ce==null||day.pe==null||!sc||sc.pct==null){b.style.display='none';return;}
 const pc=sc.pct,dc=day.ce||0,dp=day.pe||0;let n='NEUTRAL',bg='#eee',col='#555',tip='';
 if(pc>=0.1){if(dc<0){n='SHORT COVERING';bg='#dff3e6';col='#087b42';tip='price up, Call OI falling';}else if(dp>0){n='LONG BUILDUP';bg='#dff3e6';col='#087b42';tip='price up, Put OI rising';}}
 else if(pc<=-0.1){if(dp<0){n='LONG UNWINDING';bg='#fbe0e0';col='#c52b2b';tip='price down, Put OI falling';}else if(dc>0){n='SHORT BUILDUP';bg='#fbe0e0';col='#c52b2b';tip='price down, Call OI rising';}}
 b.style.display='inline-block';b.style.background=bg;b.style.color=col;b.title=tip;
 b.innerHTML='<b style="font-size:12px">'+n+'</b>'+(tip?' <span style="opacity:.8;font-size:10px">'+tip+'</span>':'');
}
function moodRender(cd){
 try{buRender(cd);}catch(e){}
 const el=document.getElementById('mood');
 const day=cd.day,sc=cd.spot_chg;
 if(!day||day.ce==null||sc==null){window.mScore=null;el.style.display='none';return;}
 let sc_=0;const why=[];
 const pcr=cd.pcr;
 if(pcr!=null){if(pcr>=1.1){sc_++;why.push('PCR high');}else if(pcr<=0.8){sc_--;why.push('PCR low');}}
 const dp=day.pe||0,dc=day.ce||0;
 if(dp>0&&dp>dc*1.2){sc_++;why.push('Put OI adding more');}
 else if(dc>0&&dc>dp*1.2){sc_--;why.push('Call OI adding more');}
 else if(dc<0&&dp>=0){sc_++;why.push('Call OI reducing');}
 else if(dp<0&&dc>=0){sc_--;why.push('Put OI reducing');}
 const pc=sc.pct;
 if(pc!=null){if(pc>=0.15){sc_++;why.push('Spot up');}else if(pc<=-0.15){sc_--;why.push('Spot down');}}
 const t=cd.timeframes&&cd.timeframes['15'];
 if(t&&t.ce!=null){const d=(t.pe||0)-(t.ce||0);if(d>0&&Math.abs(d)>Math.abs(t.ce||0)*0.2){sc_++;why.push('15m: Put side stronger');}else if(d<0&&Math.abs(d)>Math.abs(t.pe||0)*0.2){sc_--;why.push('15m: Call side stronger');}}
 let name,bg,col;
 if(sc_>=2){name='BULLISH';bg='#dff3e6';col='#087b42';}
 else if(sc_<=-2){name='BEARISH';bg='#fbe0e0';col='#c52b2b';}
 else if(sc_===1){name='MILD BULLISH';bg='#eef8f1';col='#2f7d52';}
 else if(sc_===-1){name='MILD BEARISH';bg='#fdeeee';col='#b04040';}
 else{name='SIDEWAYS';bg='#fff3cd';col='#8a6200';}
 window.mScore=sc_;window.mWhy=why;
 el.style.display='inline-block';el.style.background=bg;el.style.color=col;
 el.innerHTML='<b style="font-size:12px">'+name+'</b> <span style="opacity:.8">· '+(sc_>0?'+':'')+sc_+'</span>';
}
window.sigMin=false;try{window.sigMin=localStorage.getItem('sigMin')==='1'}catch(e){}
function sigTog(){window.sigMin=!window.sigMin;try{localStorage.setItem('sigMin',window.sigMin?'1':'0')}catch(e){}sigDraw();}
function sigDraw(){
 const el=document.getElementById('sigBox'),ar=document.getElementById('sigA');if(!el)return;
 if(ar)ar.textContent=window.sigMin?'▶':'▼';
 const j=window.sigJ;
 if(!j||j.score==null||Date.now()/1000-j.ts>180){el.innerHTML='<div class="status">Waiting for market data (after 09:15)…</div>';return;}
 const t=j.score;let bg,col;
 if(j.label==='SB'){bg='#c9ecd5';col='#066a38';}else if(j.label==='B'){bg='#dff3e6';col='#087b42';}
 else if(j.label==='SS'){bg='#f6c9c9';col='#a31f1f';}else if(j.label==='S'){bg='#fbe0e0';col='#c52b2b';}else{bg='#fff3cd';col='#8a6200';}
 const ic={SB:'▲▲ ',B:'▲ ',SS:'▼▼ ',S:'▼ ',W:'● '}[j.label]||'';
 if(window.sigMin){
  el.innerHTML='<div style="background:'+bg+';color:'+col+';border-radius:8px;padding:5px 10px;font-size:13px;font-weight:700">'+ic+j.name+' <span style="font-weight:400;font-size:11px">('+(t>0?'+':'')+t+')</span></div>';
  return;
 }
 el.innerHTML='<div style="background:'+bg+';color:'+col+';border-radius:10px;padding:10px 12px"><div style="font-size:16px;font-weight:700">'+ic+j.name+'</div><div style="font-size:11px">Score '+(t>0?'+':'')+t+' (range -6 to +6)</div></div>'+
  '<div class="status" style="margin-top:6px">'+((j.why&&j.why.length)?j.why.join(' · '):'No clear points')+'</div>'+
  (j.sent?'<div class="status">Last push sent: '+({SB:'STRONG BUY',B:'BUY',SS:'STRONG SELL',S:'SELL',W:'WAIT'}[j.sent]||j.sent)+'</div>':'');
}
async function sigRender(){
 try{
  const r=await fetch('/signal',{cache:'no-store'});if(!r.ok)return;window.sigJ=await r.json();sigDraw();
 }catch(e){}
}
sigRender();setInterval(sigRender,5000);
async function askAI(){
 const b=document.getElementById('aiBtn'),o=document.getElementById('aiOut');
 b.textContent='Thinking…';o.textContent='';
 try{const r=await fetch('/ai',{cache:'no-store'});const j=await r.json();o.textContent=j.err?('⚠ '+j.err):j.text;}
 catch(e){o.textContent='⚠ Could not reach the server.';}
 b.textContent='AI analysis';
}
function lvlRender(cd){
 const el=document.getElementById('lvlLine'),rows=cd.rows||[],sp=cd.spot;
 if(!sp||!rows.length){el.innerHTML='';return;}
 let R=null,S=null;
 rows.forEach(r=>(r.tags||[]).forEach(t=>{
  if(t.side==='R'&&r.strike>=sp&&(!R||r.strike<R.s))R={s:r.strike,g:t.grade};
  if(t.side==='S'&&r.strike<=sp&&(!S||r.strike>S.s))S={s:r.strike,g:t.grade};
 }));
 const f=v=>Math.round(Math.abs(v)).toLocaleString('en-IN');
 el.innerHTML='<div class="red"><b>'+(R?'Resistance '+fmt(R.s)+'</b> ('+R.g+') · '+f(R.s-sp)+' pts above':'Resistance —</b>')+'</div><div class="green"><b>'+(S?'Support '+fmt(S.s)+'</b> ('+S.g+') · '+f(sp-S.s)+' pts below':'Support —</b>')+'</div>';
}
function checkStale(){
 const b=document.getElementById('warnBox');if(!b)return;
 if(!latest){b.style.display='none';return;}
 const age=latest.updated_ts?(Date.now()/1000-latest.updated_ts):0;
 let m='';
 if(latest.connected===false)m='⚠ SAHI not connected — data may be old. '+(latest.error||'');
 else if(age>120)m='⚠ Data is '+Math.round(age/60)+' min old — server may be sleeping or not updating.';
 b.textContent=m;b.style.display=m?'block':'none';
}
setInterval(checkStale,5000);
let lastBu=0;
function checkBuildup(cd){
 return;
 const box=document.getElementById('buBox');
 if(!document.getElementById('buOn').checked){box.style.display='none';return;}
 const m=document.getElementById('buMin').value;
 const th=(Number(document.getElementById('buTh').value)||0)*1000;
 const hits=[];
 (cd.rows||[]).forEach(r=>{
  ['ce','pe'].forEach(sd=>{
   const p=r[sd+'_p'+m+'m'],o=r[sd+'_'+m+'m'];
   if(p!=null&&o!=null&&p>0&&o>0&&o>=th){
    hits.push(fmt(r.strike)+' '+sd.toUpperCase()+' Long Build-up · OI '+signed(o)+' · price +'+p.toFixed(2));
   }
  });
 });
 if(!hits.length){box.style.display='none';return;}
 box.innerHTML='🟢 Last '+m+' min:<br>'+hits.slice(0,6).join('<br>')+(hits.length>6?'<br>+'+(hits.length-6)+' more':'');
 box.style.display='block';
 const now=Date.now();
 if(now-lastBu>120000){
  lastBu=now;
  try{if(navigator.vibrate)navigator.vibrate([150,80,150]);}catch(e){}
  try{if(window.Notification&&Notification.permission==='granted')new Notification('Long Build-up',{body:hits.slice(0,3).join(' | ')});}catch(e){}
 }
}
function checkAlert(cd){
 return;
 const box=document.getElementById('alertBox');
 const am=document.getElementById('alertMin').value;
 const t=cd.timeframes&&cd.timeframes[am];
 const th=(Number(document.getElementById('alertTh').value)||0)*100000;
 if(!t||t.ce==null||th<=0){box.style.display='none';return;}
 const hit=[];
 if(Math.abs(t.ce)>=th)hit.push('Call OI '+signed(t.ce));
 if(Math.abs(t.pe)>=th)hit.push('Put OI '+signed(t.pe));
 if(!hit.length){box.style.display='none';return;}
 box.textContent='⚠ Last '+am+' min: '+hit.join(' · ');
 box.style.display='block';
 const now=Date.now();
 if(now-lastAlert>120000){
  lastAlert=now;
  try{if(navigator.vibrate)navigator.vibrate([200,100,200]);}catch(e){}
  try{if(window.Notification&&Notification.permission==='granted')new Notification('NIFTY OI alert',{body:hit.join(' · ')});}catch(e){}
 }
}
function enableNotify(){
 try{
  if(!window.Notification){alert('Notifications are not supported here.');return;}
  Notification.requestPermission();
 }catch(e){}
}
function render(){
 if(!latest)return;
 const d=latest;
 setText('status',(d.connected?'CONNECTED':'NOT CONNECTED')+' · Last update: '+(d.updated||'—')+(d.error?' · '+d.error:'')+(d.note?' · '+d.note:'')+(d.dhan_note?' · '+d.dhan_note:''));
 checkStale();
 const cd=curData();
 if(!cd)return;
 lvlRender(cd);
 moodRender(cd);
 checkBuildup(cd);
 const lateT=(cd.day&&cd.day.late)?cd.day.since:((cd.pcr_chg&&cd.pcr_chg.late)?cd.pcr_chg.since:null);
 if(lateT)setText('status',document.getElementById('status').textContent+' · Note: counting started '+lateT+' (service started after 09:15)');
 const ib=document.getElementById('idxBar'),ids=d.indices||['NIFTY'];
 ib.innerHTML=ids.length>1?ids.map(n=>'<button data-n="'+n+'" class="'+(n===idx?'active':'')+'">'+n+'</button>').join(''):'';
 ib.querySelectorAll('button').forEach(b=>{b.onclick=()=>pickIdx(b.getAttribute('data-n'));});
 const bar=document.getElementById('expBar');
 const list=expList();
 const curE=list.find(e=>e.key===sel);
 bar.innerHTML=list.length>1?'<button id="expBtn" class="expb">'+(curE?fmtExpiry(curE.raw):'—')+' ▼</button>':'';
 const eb=document.getElementById('expBtn');
 if(eb)eb.onclick=()=>openExp(list);
 setText('spot',fmt(cd.spot));
 {const _s=cd.spot_chg;document.getElementById('spot').className='value '+(_s&&_s.diff>0?'green':(_s&&_s.diff<0?'red':'purple'));}
 setText('expiry',fmtExpiry(cd.expiry));
 setText('atm',fmt(cd.atm));
 const sc=cd.spot_chg,se=document.getElementById('spotChg');
 if(sc){
  const sg2=sc.diff>0?'+':'';
  se.className='label '+(sc.diff>0?'green':(sc.diff<0?'red':''));
  se.textContent=sg2+sc.diff.toFixed(1)+(sc.pct==null?'':' ('+sg2+sc.pct.toFixed(2)+'%)');
 }else{se.className='label';se.textContent='—';}
 setText('pcr',fmt(cd.pcr));
 {const _p=cd.pcr==null?null:Math.round(cd.pcr*100)/100;document.getElementById('pcr').className='value '+(_p==null||_p===0.8?'purple':(_p>0.8?'green':'red'));}
 const pc=cd.pcr_chg,pe_=document.getElementById('pcrChg');
 if(pc){
  const sg=pc.diff>0?'+':'';
  pe_.className='label '+(pc.diff>0?'red':(pc.diff<0?'green':''));
  pe_.textContent=sg+pc.diff.toFixed(3)+(pc.pct==null?'':' ('+sg+pc.pct.toFixed(2)+'%)');
 }else{
  pe_.className='label';
  pe_.textContent='—';
 }
 setText('ce',fmt(cd.ce_total));
 setText('pe',fmt(cd.pe_total));
 const day=cd.day||{};
 setText('dayCe',signed(day.ce));
 setText('dayPe',signed(day.pe));
 setText('dayCePct',pct(day.ce_pct));
 setText('dayPePct',pct(day.pe_pct));
 (function(){const c=day.ce>0?'red':(day.ce<0?'green':''),p=day.pe>0?'green':(day.pe<0?'red':'');
  const a1=document.getElementById('dayCe').parentNode,a2=document.getElementById('dayPe').parentNode;
  a1.classList.remove('red','green');a2.classList.remove('red','green');
  if(c)a1.classList.add(c);if(p)a2.classList.add(p);})();
 const tp=day.top||{};
 document.getElementById('dayCeTop').innerHTML=grossLine(day.gross,'ce')+topLine(tp.ce_add,'Added:','red')+topLine(tp.ce_red,'Reduced:','green');
 document.getElementById('dayPeTop').innerHTML=grossLine(day.gross,'pe')+topLine(tp.pe_add,'Added:','green')+topLine(tp.pe_red,'Reduced:','red');
 setText('maxPain',fmt(cd.max_pain));
 const cc=v=>(v==null||v===0)?'':(v>0?'red':'green');const pcc=v=>(v==null||v===0)?'':(v>0?'green':'red');
 const rr=cd.rows||[],ai=rr.findIndex(r=>r.is_atm);
 const sl=ai<0?[]:rr.slice(Math.max(0,ai-2),ai+3);
 const sk=swT==='day'?'day':swT+'m';document.getElementById('swW').textContent=swT==='day'?'today':'last '+(swT==='60'?'1h':(swT==='120'?'2h':swT+' min'));
 {const w=swT==='day'?'day':swT;document.getElementById('nearGrid').innerHTML='<div class="sgr sgh"><span class="a">CALL (CE)</span><span class="m">STRIKE</span><span class="b">PUT (PE)</span></div>'+(sl.map(r=>'<div class="sgr'+(r.is_atm?' sga':'')+'">'+bn(r.g,'ce',w)+'<div class="sgs">'+fmt(r.strike)+(r.is_atm?'<small>ATM</small>':'')+'</div>'+bn(r.g,'pe',w)+'</div>').join('')||'<div class="status">\u2014</div>');}
 const totals=(cd.timeframes||{})[String(tf)]||{};
 setText('callDelta',signed(totals.ce));
 setText('putDelta',signed(totals.pe));
 document.getElementById('rows').innerHTML=(cd.rows||[]).map(r=>
 '<tr class="'+(r.is_atm?'atm':'')+'"><td class="red">'+fmt(r.ce_oi)+'</td><td class="'+ccl(r['ce_'+tk()])+'">'+signed(r['ce_'+tk()])+'</td><td>'+fmt(r.strike)+tagHtml(r)+'</td><td class="'+pcl(r['pe_'+tk()])+'">'+signed(r['pe_'+tk()])+'</td><td class="green">'+fmt(r.pe_oi)+'</td></tr>'
 ).join('')||'<tr><td colspan="5">No option rows</td></tr>';
 renderPrice(cd);
 document.getElementById('barChart').innerHTML=barChart(cd.chart,cd.atm)+'<div style="margin-top:6px">'+barTip(cd.chart||[])+'</div>';
 renderCandles();
 if(liveSpot&&Date.now()-liveSpot.t<6000)applyLive();
 checkAlert(cd);
}
async function load(){
 try{latest=await(await fetch('/data',{cache:'no-store'})).json();render();}
 catch(e){document.getElementById('status').textContent='Dashboard connection error: '+e;}
}
try{const v=localStorage.getItem('alertTh');if(v)document.getElementById('alertTh').value=v;}catch(e){}
try{['buOn','buMin','buTh'].forEach(id=>{const v=localStorage.getItem(id);if(v!=null){const e=document.getElementById(id);if(e.type==='checkbox')e.checked=(v==='1');else e.value=v;}});}catch(e){}
['buOn','buMin','buTh'].forEach(id=>{document.getElementById(id).addEventListener('change',e=>{try{localStorage.setItem(id,e.target.type==='checkbox'?(e.target.checked?'1':'0'):e.target.value);}catch(x){}render();});});
try{const m=localStorage.getItem('alertMin');if(m)document.getElementById('alertMin').value=m;}catch(e){}
document.getElementById('alertMin').addEventListener('change',e=>{try{localStorage.setItem('alertMin',e.target.value);}catch(x){}render();});
document.getElementById('alertTh').addEventListener('change',e=>{try{localStorage.setItem('alertTh',e.target.value);}catch(x){}render();});
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js').catch(()=>{});}
function setupFold(){
 document.querySelectorAll('section.panel').forEach(function(sec,i){
  const h=sec.querySelector('h2');
  if(!h||h.getAttribute('onclick')||h.dataset.fold)return;
  h.dataset.fold='1';
  const key='c_'+(sec.id||('p'+i));
  const ar=document.createElement('span');ar.style.cssText='float:right;font-size:13px;opacity:.7';
  h.appendChild(ar);h.style.cursor='pointer';h.style.userSelect='none';
  const apply=function(shut){sec.classList.toggle('cl',shut);ar.textContent=shut?'\u25B6':'\u25BC';};
  let shut=(key==='c_pCan');try{const q=localStorage.getItem(key);if(q!==null)shut=(q==='1');}catch(e){}
  apply(shut);
  h.addEventListener('click',function(){shut=!shut;apply(shut);try{localStorage.setItem(key,shut?'1':'0');}catch(e){}});
 });
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',setupFold);else setupFold();
function hEsc(t){return String(t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function hShade(p){if(p==null)return '#9a948a';const a=Math.min(1,Math.abs(p)/1.5),b=p>=0?[8,123,66]:[197,43,43];return 'rgba('+b[0]+','+b[1]+','+b[2]+','+(0.4+a*0.6).toFixed(2)+')';}
window.heatSel=null;window.heatRows=[];window.heatAll=[];
function heatPick(sym){window.heatSel=(window.heatSel===sym?null:sym);heatDraw();}
function heatDraw(){
 {const d0=document.getElementById('heatDet'),g0=document.getElementById('heatGrid');if(d0&&g0&&d0.parentNode===g0)g0.parentNode.insertBefore(d0,g0.nextSibling);}
 const rows=window.heatRows.slice(),g=document.getElementById('heatGrid'),bar=document.getElementById('heatBar'),dt=document.getElementById('heatDet'),mv=document.getElementById('heatMv');if(!g)return;
 if(!rows.length){g.innerHTML='';bar.innerHTML='<div class="status">'+(window.heatErr?hEsc(window.heatErr):'Collecting stock prices\u2026')+'</div>';dt.innerHTML='';mv.innerHTML='';return;}
 rows.sort(function(a,b){return (b[3]==null?-99:b[3])-(a[3]==null?-99:a[3]);});
 let up=0,dn=0;rows.forEach(function(r){if(r[3]==null)return;if(r[3]>=0)up++;else dn++;});const tot=Math.max(1,up+dn);
 bar.innerHTML='<div style="display:flex;height:24px;border-radius:4px;overflow:hidden;font-size:12px;font-weight:700;color:#fff"><div style="background:#087b42;width:'+(up/tot*100).toFixed(1)+'%;padding:4px 8px;white-space:nowrap;overflow:hidden;min-width:104px;box-sizing:border-box">Up '+up+' \u00b7 Buy '+Math.round(up/Math.max(1,up+dn)*100)+'%</div><div style="background:#c52b2b;flex:1;padding:4px 8px;text-align:right;white-space:nowrap;overflow:hidden;min-width:112px;box-sizing:border-box">Down '+dn+' \u00b7 Sell '+Math.round(dn/Math.max(1,up+dn)*100)+'%</div></div>';
 let h='';rows.forEach(function(r){const sel=window.heatSel===r[0];
  h+='<div onclick="heatPick(this.dataset.s)" data-s="'+hEsc(r[0])+'" style="cursor:pointer;background:'+hShade(r[3])+';border:2px solid '+(sel?'#7a3bd1':'transparent')+';border-radius:6px;padding:6px 1px;text-align:center;color:#fff;min-width:0"><div style="font-size:9.5px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;letter-spacing:-.2px">'+hEsc(r[0])+'</div><div style="font-size:11px">'+(r[3]==null?'\u2014':(r[3]>=0?'+':'')+r[3].toFixed(2)+'%')+'</div></div>';});
 g.innerHTML=h;
 const s=window.heatSel?rows.find(function(r){return r[0]===window.heatSel;}):null;
 if(s){const c=(s[2]||0)>=0?'#087b42':'#c52b2b',sg=(s[2]||0)>=0?'+':'';
  dt.innerHTML='<div style="background:#f4f1f8;border-radius:10px;padding:10px 12px;margin-top:8px"><div style="display:flex;justify-content:space-between;align-items:baseline"><span><b style="font-size:16px">'+hEsc(s[0])+'</b> '+cpBtn(s[0])+'</span><b style="font-size:18px;color:'+c+'">'+s[1].toFixed(2)+'</b></div>'+
   (s[2]==null?'':'<div style="font-size:13px;color:'+c+'">'+sg+s[2].toFixed(2)+' ('+sg+s[3].toFixed(2)+'%) vs previous close '+(s[7]==null?'':s[7].toFixed(2))+'</div>')+(s[123]==null?'':'<div style="font-size:12px;color:#6f6878">Previous day: <b style="color:'+(s[123]>=0?'#087b42':'#c52b2b')+'">'+(s[123]>=0?'+':'')+s[123].toFixed(2)+'%</b></div>')+
   '<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin-top:8px;font-size:12px"><div><span style="color:#6f6878">High</span><br>'+(s[4]==null?'\u2014':s[4].toFixed(1))+'</div><div><span style="color:#6f6878">Low</span><br>'+(s[5]==null?'\u2014':s[5].toFixed(1))+'</div><div><span style="color:#6f6878">EMA 9</span><br>'+(s[8]==null?'\u2014':s[8].toFixed(1))+'</div><div><span style="color:#6f6878">EMA 21</span><br>'+(s[9]==null?'\u2014':s[9].toFixed(1))+'</div></div><div style="font-size:12px;color:#6f6878;margin-top:6px">Volume '+(s[6]==null?'\u2014':cvFmt(s[6]))+'</div>'+todayH(s)+bsH(s)+pvH(s)+btBoth(s)+'</div>';
 }else dt.innerHTML='<div class="status" style="margin-top:6px">Tap a stock to see details</div>';
 dt.style.gridColumn='1 / -1';
 if(s){const ix=rows.findIndex(function(r){return r[0]===s[0];}),cols=Math.max(1,getComputedStyle(g).gridTemplateColumns.split(' ').length),end=Math.min(rows.length-1,(Math.floor(ix/cols)+1)*cols-1);if(g.children[end])g.insertBefore(dt,g.children[end].nextSibling);}
 const wp=rows.filter(function(r){return r[3]!=null;}),gn=wp.slice(0,3),ls=wp.slice(-3).reverse();
 const f=function(a,col){return a.map(function(r){return hEsc(r[0])+' '+(r[3]>=0?'+':'')+r[3].toFixed(2)+'%';}).join('<br>');};
 mv.innerHTML='<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin-top:8px;font-size:12px"><div style="background:#f4f1f8;border-radius:8px;padding:6px 8px"><span style="color:#6f6878">Top gainers</span><br><span style="color:#087b42;font-weight:700">'+f(gn)+'</span></div><div style="background:#f4f1f8;border-radius:8px;padding:6px 8px"><span style="color:#6f6878">Top losers</span><br><span style="color:#c52b2b;font-weight:700">'+f(ls)+'</span></div></div>';
}
async function heatLoad(){try{const r=await fetch('/heat',{cache:'no-store'});if(!r.ok)return;const j=await r.json();try{const d=new Date(),z=function(x){return (x<10?'0':'')+x;};const e=document.getElementById('heatTs');if(e)e.textContent='Updated '+z(d.getHours())+':'+z(d.getMinutes())+':'+z(d.getSeconds());}catch(e){}window.heatAll=j.rows||[];const n5=j.n50?new Set(j.n50):null;window.heatRows=n5?window.heatAll.filter(function(r){return n5.has(r[0]);}):window.heatAll;window.heatErr=j.err||'';window.heatD=j;heatDraw();stDraw();}catch(e){}}
heatLoad();setInterval(heatLoad,4000);
try{window.stCol=(localStorage.getItem('stCol')!=='0');}catch(x){window.stCol=true;}window.stFlt=0;window.stCr=3;window.stTf=0;window.stE=0;window.emSide=3;window.emTf=4;window.stBase=8;window.stDays=3;window.stSel=null;window.stMode='nifty';
const ST_F=['All','Gainers','Losers','Near day high','Near day low','Volume','Bullish candle','Bearish candle'];
function stColApply(){const p=document.getElementById('stPanel'),b=document.getElementById('stColBtn');if(!p||!b)return;const on=window.stMode==='stocks';b.style.display=on?'':'none';const c=on&&window.stCol!==false;p.classList.toggle('col',c);b.textContent=c?'Show \u25be':'Hide \u25b4';}
function stColTog(){window.stCol=(window.stCol===false);try{localStorage.setItem('stCol',window.stCol?'1':'0');}catch(x){}stColApply();}
const GOOD_MIN=15;function gPctV(){return (window.gPct||55)/100;}function gTxt(){return (window.gPct||55)+'%+';}
function gChips(){let h='';[55,60].forEach(function(p){const on=window.gPct===p;h+='<button class="stchip'+(on?' on':'')+'" style="grid-column:span 2" onclick="window.gPct='+(on?0:p)+';stDraw()">'+(on?'\u2705 ':'')+p+'%+ past record only</button>';});return h;}
function pastB(r,B){let e=null;const lv=window.stMode==='stocks';const sd=lv?((r[2]==null||r[2]>=0)?'B':'S'):(r[B+2]||(efx(r)==='D'?'S':'B'));if(sd!=='B'&&sd!=='S')return '';
 if(lv||window.stMode==='cross'){if(!lv&&window.stTf!==0)return '';const d=window.btData;if(!d||!d.ps)return '';e=((d.ps||{})[r[0]]||{})[sd];}
 else{const c=(window.mbt||{})[(window.mTf||0)+'|'+(window.mRule||0)];if(!c||!c.d)return '';e=((((c.d.ps||{})[r[0]]||{})[window.mRule===0?'c2':'c3'])||{})[sd];}
 if(!e||!e[0])return '<br><span style="font-size:11px;color:#8a8496">Past: no record</span>';
 const n=e[0],w=e[1],p=Math.round(w/n*100);
 if(n<GOOD_MIN)return '<br><span style="font-size:11px;background:#eeeaf2;color:#4a4a5a;border-radius:8px;padding:1px 7px">Past: too few ('+n+')</span>';
 const bg=p>=60?'#dff2e6':(p>=50?'#fff3cd':'#fbe0e0'),tx=p>=60?'#087b42':(p>=50?'#8a6200':'#c52b2b');
 return '<br><span style="font-size:11px;background:'+bg+';color:'+tx+';border-radius:8px;padding:1px 7px;font-weight:700">Past '+p+'% right ('+w+' of '+n+')</span>';}
function cpBtn(sym){return '<button onclick="event.stopPropagation();cpSym(this,\''+String(sym).replace(/[^A-Za-z0-9&_-]/g,'')+'\')" style="margin-left:6px;border:1px solid #d3c8e6;background:#fff;color:#4a1d8c;border-radius:12px;padding:2px 10px;font-size:11px;font-weight:700">\u29c9 Copy</button>';}
function cpSym(b,t){const ok=function(){b.textContent='\u2713 Copied '+t;setTimeout(function(){b.textContent='\u29c9 Copy';},2500);};try{if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(ok,function(){cpOld(t,ok);});return;}}catch(e){}cpOld(t,ok);}
function cpOld(t,ok){try{const a=document.createElement('textarea');a.value=t;a.style.position='fixed';a.style.opacity='0';document.body.appendChild(a);a.focus();a.select();document.execCommand('copy');document.body.removeChild(a);ok();}catch(e){}}
function setMode(m){
 window.stMode=m;try{localStorage.setItem('mode',m);}catch(x){}
 stColApply();
 if(m==='stocks'){const t1=document.getElementById('stTf');if(t1){t1.style.display='none';t1.innerHTML='';}}
 const a=document.getElementById('niftyMain'),b=document.getElementById('stocksMain'),n=document.getElementById('navBar');
 document.body.classList.remove('intra');const sk=(m==='stocks'||m==='cross'||m==='ema'||m==='min'||m==='brk');
 if(a)a.style.display=sk?'none':'';
 if(n)n.style.display=(m==='nifty')?'':'none';
 if(b)b.style.display=sk?'block':'none';
 document.getElementById('mdN').className=(m==='nifty')?'on':'';document.getElementById('mdI').className=(m==='cross')?'on':'';document.getElementById('mdS').className=(m==='stocks')?'on':'';document.getElementById('mdE').className=(m==='ema')?'on':'';document.getElementById('mdM').className=(m==='min')?'on':'';{const bb=document.getElementById('mdB');if(bb)bb.className=(m==='brk')?'on':'';}
 const cp=document.getElementById('pCan');
 if(cp){const ar=cp.querySelector('h2 span:last-child');
  if(m==='intra'){if(window.cWasShut==null)window.cWasShut=cp.classList.contains('cl');cp.classList.remove('cl');if(ar&&ar.textContent.length===1)ar.textContent='\u25BC';if(typeof cM!=='undefined'&&cM!==1)pickC(1);}
  else if(window.cWasShut!=null){if(window.cWasShut){cp.classList.add('cl');if(ar&&ar.textContent.length===1)ar.textContent='\u25B6';}window.cWasShut=null;}}
 const ph=document.getElementById('pHeat');if(ph)ph.style.display=(m==='cross'||m==='ema'||m==='min'||m==='brk')?'none':'';window.scrollTo(0,0);if(sk)stDraw();
}
function qkDraw(){
 const el=document.getElementById('qkBox');if(!el)return;const j=window.cJ;
 if(!j||!j.c||!j.c.length){el.innerHTML='<div class="status">Collecting candle data\u2026</div>';return;}
 const sp=j.c[j.c.length-1][4];let vw=null;for(let i=(j.vwap||[]).length-1;i>=0;i--){if(j.vwap[i]!=null){vw=j.vwap[i];break;}}
 const f1=function(v){return v==null?'\u2014':v.toLocaleString('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1});};
 let dist='\u2014',dc='#6f6878';if(vw!=null){const d=sp-vw;dist=(d>=0?'+':'')+d.toFixed(1)+' pts '+(d>=0?'above':'below');dc=d>=0?'#087b42':'#c52b2b';}
 const t=function(l,v,c){return '<div style="background:#f4f1f8;border-radius:8px;padding:6px 8px"><div style="font-size:11px;color:#6f6878">'+l+'</div><div style="font-size:15px;font-weight:700;color:'+(c||'#171323')+'">'+v+'</div></div>';};
 el.innerHTML='<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px">'+t('VWAP',f1(vw),'#7a3bd1')+t('Spot vs VWAP',dist,dc)+t('Day high',f1(j.dh))+t('Day low',f1(j.dl))+'</div>';
}

function stPos(r){return (r[5]!=null&&r[4]!=null&&r[4]>r[5])?(r[1]-r[5])/(r[4]-r[5]):0.5;}
function stPick(sym){window.stSel=(window.stSel===sym?null:sym);stDraw();}
function rmH(r,i){if(!r||r[i]==null)return '<span style="color:#aaa">\u2014</span>';const v=r[i],rc=v>=51?'#087b42':(v<=49?'#c52b2b':'#8a6200'),rb=v>=51?'#dff3e6':(v<=49?'#fbe0e0':'#fff3cd'),m=r[i+1],h=r[i+2],f=function(x){return x==null?'\u2014':(x>=0?'+':'')+x.toFixed(2)+'%';},k=function(x){return x==null?'#888':(x>=0?'#087b42':'#c52b2b');};
 return '<span style="background:'+rb+';color:'+rc+';border-radius:6px;padding:1px 6px;font-size:11px">RSI '+v.toFixed(1)+'</span><br><span style="font-size:11px;color:'+k(m)+'">MACD '+f(m)+'</span><br><span style="font-size:11px;color:'+k(h)+'">Hist '+f(h)+'</span>';}
function pvH(s){const p=s[52];if(p==null||s[1]==null)return '';const d=(s[1]/p-1)*100,k=d>=0?'#087b42':'#c52b2b';
 return '<div style="margin-top:8px;display:flex;justify-content:space-between;font-size:12px"><span style="color:#6f6878">Pivot (daily)</span><span><span style="color:'+k+'">'+p.toFixed(1)+'</span> <b style="color:'+k+'">'+(d>=0?'+':'')+d.toFixed(1)+'%</b></span></div>';}
function todayH(s){const p=s[1];if(p==null)return '';const G='#087b42',R='#c52b2b',M='#6f6878';let L=[];
 const e9=s[8],e21=s[9];
 if(e9!=null&&e21!=null){const a9=p>=e9,a21=p>=e21;L.push(a9&&a21?['Price is above EMA 9 and EMA 21 (daily)',G]:(!a9&&!a21?['Price is below EMA 9 and EMA 21 (daily)',R]:['Price is between EMA 9 and EMA 21 (daily)',M]));}
 if(s[4]!=null&&s[5]!=null&&s[4]>s[5]){const q=Math.round((p-s[5])/(s[4]-s[5])*100);L.push(['Today\u2019s range: price is at '+q+'% (0% = day low, 100% = day high)',q>=66?G:(q<=33?R:M)]);}
 if(s[52]!=null){L.push([p>=s[52]?'Price is above today\u2019s pivot':'Price is below today\u2019s pivot',p>=s[52]?G:R]);}
 let h='<div style="background:#fff;border:1px solid #e3dcee;border-radius:8px;padding:8px 10px;margin-top:10px"><div style="font-size:12px;font-weight:700;color:#4a1d8c">Today at a glance</div>';
 L.forEach(function(x){h+='<div style="font-size:12px;margin-top:3px;color:'+x[1]+'">\u2022 '+x[0]+'</div>';});
 const T=[['1 Day',8],['1 Min',75],['5 Min',83],['15 Min',91],['30 Min',99]];let c='';
 T.forEach(function(t){const a=s[t[1]],b2=s[t[1]+1];if(a==null||b2==null)return;const up=a>b2,col=up?G:R,ty=s[t[1]+2],ag=s[t[1]+3];c+='<div style="font-size:12px;margin-top:3px"><b>'+t[0]+'</b>: <span style="color:'+col+';font-weight:700">'+(up?'EMA 9 above 21 (up)':'EMA 9 below 21 (down)')+'</span>'+((ty==='B'||ty==='S')&&ag!=null?' <span style="color:'+M+'">\u00b7 candle cross '+(ag===0?'now':ag+' candle'+(ag>1?'s':'')+' ago')+'</span>':'')+'</div>';});
 if(c)h+='<div style="font-size:11px;color:'+M+';margin-top:6px">EMA 9/21 now, by time frame</div>'+c;
 return h+'</div>';}
function bsH(s){const b=s[45],l=s[46];if(b==null||l==null)return '';const t=b+l;
 if(t<=0)return '<div style="font-size:11px;color:#6f6878;margin-top:8px">Buy/Sell volume: collecting since last restart\u2026</div>';
 const bp=Math.round(b/t*100),cov=(s[6]>0)?t/s[6]:null,sm=(cov!=null&&cov<0.05),cB=sm?'#9c96a8':'#087b42',cS=sm?'#b8b2c2':'#c52b2b';
 return '<div style="margin-top:8px;font-size:11px;color:#6f6878">Volume split (estimate)'+(sm?' \u00b7 small sample, do not rely':'')+'</div><div style="display:flex;height:20px;border-radius:4px;overflow:hidden;font-size:11px;font-weight:700;color:#fff;margin-top:3px"><div style="background:'+cB+';width:'+bp+'%;padding:2px 6px;white-space:nowrap;overflow:hidden;min-width:62px;box-sizing:border-box">Buy '+bp+'%</div><div style="background:'+cS+';flex:1;padding:2px 6px;text-align:right;white-space:nowrap;overflow:hidden;min-width:62px;box-sizing:border-box">Sell '+(100-bp)+'%</div></div><div style="display:flex;justify-content:space-between;font-size:11px;color:#6f6878;margin-top:2px"><span>'+cvFmt(b)+'</span><span>'+cvFmt(l)+'</span></div>'+(cov!=null?'<div style="font-size:11px;color:#6f6878;margin-top:2px">Counted '+cvFmt(t)+' of '+cvFmt(s[6])+' traded today ('+Math.round(cov*100)+'%)'+(sm?'. Too little data yet, this split can be misleading.':'')+'</div>':'');}
function vbH(r){let h='';const x=r[6];if(x!=null){h+='<br><span style="font-size:11px;font-weight:600;color:#4a1d8c">Vol '+(r[6]!=null?cvFmt(r[6]):'\u2014')+'</span>';}
 const b=r[45],l=r[46];if(b!=null&&l!=null&&b+l>0){const p=Math.round(b/(b+l)*100),sm=(r[6]>0&&(b+l)/r[6]<0.05),c1=sm?'#9c96a8':'#087b42',c2=sm?'#b8b2c2':'#c52b2b';h+='<div style="display:flex;height:6px;border-radius:3px;overflow:hidden;margin:4px 6px 0"><div style="background:'+c1+';width:'+p+'%"></div><div style="background:'+c2+';flex:1"></div></div><div style="font-size:11px;font-weight:700"><span style="color:'+c1+'">Buy '+p+'%</span> <span style="color:#6f6878">\u00b7</span> <span style="color:'+c2+'">Sell '+(100-p)+'%</span>'+(sm?' <span style="font-weight:400;color:#8a8494">(few data)</span>':'')+'</div>';}
 else h+='<div style="font-size:10px;color:#8a8494;margin-top:4px">Buy/Sell: waiting for live data</div>';
 return h;}
function pdH(r){const v=r[123];return v==null?'':'<br><span style="font-size:10.5px;color:#6f6878">Prev day <b style="color:'+(v>=0?'#087b42':'#c52b2b')+'">'+(v>=0?'+':'')+v.toFixed(2)+'%</b></span>';}
function restoreDet(){const dt=document.getElementById('stDet'),rw=document.getElementById('stRows');if(dt&&rw&&dt.parentNode===rw)rw.parentNode.insertBefore(dt,rw.nextSibling);}
function placeDet(sym){restoreDet();if(!sym)return;const dt=document.getElementById('stDet'),rw=document.getElementById('stRows');if(!dt||!rw)return;const k=rw.querySelectorAll('[data-s]');for(let i=0;i<k.length;i++){if(k[i].dataset.s===sym){k[i].parentNode.insertBefore(dt,k[i].nextSibling);return;}}}
function emDraw(){restoreDet();
 const hh=document.getElementById('stHdr');if(hh)hh.style.display='none';
 const bar=document.getElementById('stBar'),fl=document.getElementById('stFt'),tw=document.getElementById('stTf');if(!bar)return;
 document.getElementById('stDyw').style.display='none';
 const hr=window.emTf===4,mn=window.emTf<=1||hr,wk=window.emTf===3,MB=hr?138:124+7*(window.emTf||0),SB=75+16*(window.emTf||0),E50I=119+(window.emTf===1?2:0),IE=mn?MB:(wk?30:24),IT=mn?MB+1:(wk?31:28),IA=mn?MB+2:(wk?32:29);
 document.getElementById('stTitle').innerHTML='EMA 200 <span class="status">F&amp;O stocks \u00b7 '+(['1 Min','15 Min','1 Day','1 Week','1 Hour'][window.emTf||0])+'</span>';
 let th='';[['1 Hour',4],['1 Day',2],['1 Week',3]].forEach(function(p){th+='<button class="stchip'+(p[1]===window.emTf?' on':'')+'" onclick="window.emTf='+p[1]+';emDraw()">'+p[0]+'</button>';});tw.innerHTML=th;tw.style.display='';tw.classList.remove('eq4');tw.classList.remove('eq5');tw.classList.add('eq3');
 const hd=window.heatD||{};
 const all=(window.heatAll||[]).filter(function(r){return r[IE]!=null&&r[1]!=null&&r[IT]&&r[IA]!=null&&r[IA]<3;}).map(function(r){return {r:r,d:(r[1]/r[IE]-1)*100};});
 const up=all.filter(function(x){return x.r[IT]==='B';}),dn=all.filter(function(x){return x.r[IT]==='S';}),tot=Math.max(1,up.length+dn.length);
 const loading=hr?(!(hd.h2n>=hd.dtot)):mn?(!hd.m1n):(wk?(hd.w200n!=null&&hd.w200n<hd.dtot):(hd.dn!=null&&hd.dn<hd.dtot));
 const lmsg=hr?'Loading hourly candles '+(hd.h2n||0)+'/'+hd.dtot+'\u2026'+(hd.h2err?' Problem: '+hd.h2err:(!hd.dday?' (waiting for daily candles first)':'')):mn?'Loading minute candles\u2026':wk?'Loading weekly history '+(hd.w200n||0)+'/'+hd.dtot+'\u2026':'Loading daily candles '+hd.dn+'/'+hd.dtot+'\u2026';
 bar.innerHTML=(window.heatAll||[]).length?'<div style="display:flex;height:22px;border-radius:4px;overflow:hidden;font-size:12px;font-weight:700;color:#fff"><div style="background:#087b42;width:'+(up.length/tot*100).toFixed(1)+'%;padding:3px 8px;white-space:nowrap;overflow:hidden;min-width:104px;box-sizing:border-box">Cross up '+up.length+'</div><div style="background:#c52b2b;flex:1;padding:3px 8px;text-align:right;white-space:nowrap;overflow:hidden;min-width:112px;box-sizing:border-box">Cross down '+dn.length+'</div></div>':'<div class="status">'+(loading?lmsg:'Collecting stock prices\u2026')+'</div>';
 window.emSide=3;fl.innerHTML='';fl.style.display='none';
 if(mn&&!loading&&!(window.heatAll||[]).some(function(r){return r[MB]!=null;})){bar.innerHTML='';document.getElementById('stRows').innerHTML='<div class="status" style="padding:10px">Not enough history yet: EMA 200 on '+(['1-minute','15-minute','','','1-hour'][window.emTf])+' candles needs '+(hr?'about 200 hourly candles (about 30 trading days), loaded after every restart':(window.emTf===0?'about 1 trading day':'about 8 trading days')+' of 1-minute data. It builds up after every restart')+', please check again later.</div>';document.getElementById('stNote').textContent='';document.getElementById('stDet').innerHTML='';return;}
 const A3=window.emSide===2,G5=window.emSide===3,GI=mn?MB+3:(wk?63:59);
 const L=G5?(window.heatAll||[]).filter(function(r){return r[1]!=null&&r[GI+3]!=null&&(r[GI]==='U'||r[GI]==='D');}).map(function(r){return {r:r,d:(r[1]/r[GI+3]-1)*100};}).sort(function(a,b){return (a.r[GI]==='U'?0:1)-(b.r[GI]==='U'?0:1)||a.r[GI+1]-b.r[GI+1];}):A3?((wk||hr)?[]:mn?(window.heatAll||[]).filter(function(r){return r[1]!=null&&r[E50I]!=null&&r[SB+3]!=null&&r[SB+3]<5&&((r[SB+2]==='B'&&r[SB+4]==='U')||(r[SB+2]==='S'&&r[SB+4]==='D'));}).map(function(r){return {r:r,d:(r[1]/r[E50I]-1)*100};}).sort(function(a,b){return a.r[SB+3]-b.r[SB+3]||Math.abs(a.d)-Math.abs(b.d);}):(window.heatAll||[]).filter(function(r){return r[1]!=null&&r[61]!=null&&((r[57]==='B'&&r[58]==='U')||(r[57]==='S'&&r[58]==='D'));}).map(function(r){return {r:r,d:(r[1]/r[61]-1)*100};}).sort(function(a,b){return (a.r[57]==='B'?0:1)-(b.r[57]==='B'?0:1)||Math.abs(a.d)-Math.abs(b.d);})):(window.emSide===0?up:dn).slice().sort(function(a,b){return a.r[IA]-b.r[IA]||Math.abs(a.d)-Math.abs(b.d);});
 let rh='';
 if(!L.length)rh='<div class="status" style="padding:10px">'+(G5?(loading?lmsg:'No stock crossed EMA 50 and 200 in the last 3 candles. This is rare, so an empty list is normal'):A3?((wk||hr)?'This filter works on 1 Day only':(loading?lmsg:'No stock has all signals today. This is very rare, so an empty list is normal')):(loading?lmsg:'No stock has crossed EMA 200 in the last 3 candles'))+'</div>';
 else rh=G5?'<div style="font-weight:700;font-size:13px;margin:10px 4px 2px;color:#4a1d8c">EMA 50 crossed EMA 200 in the last 3 candles ('+L.length+')</div>':A3?'<div style="font-weight:700;font-size:13px;margin:10px 4px 2px;color:#4a1d8c">Candle + EMA9 cross over 21 and 50 today ('+L.length+')</div>':'<div style="font-weight:700;font-size:13px;margin:10px 4px 2px;color:'+(window.emSide===0?'#087b42':'#c52b2b')+'">Candle crossed '+(window.emSide===0?'above':'below')+' EMA 200 ('+L.length+')</div>';
 L.forEach(function(x){const r=x.r,TT=G5?(r[GI]==='U'?'B':'S'):A3?(mn?r[SB+2]:r[57]):r[IT],g=G5?r[GI+1]:A3?(mn?r[SB+3]:0):r[IA],c=TT==='B'?'#087b42':'#c52b2b',bg=TT==='B'?'#dff3e6':'#fbe0e0',u=mn?'m':(wk?'w':'d');rh+='<div onclick="emPick(this.dataset.s)" data-s="'+hEsc(r[0])+'" style="cursor:pointer;display:grid;grid-template-columns:1.1fr 1.1fr 0.9fr;gap:4px;align-items:center;border-top:0.5px solid #eee;padding:8px 2px;background:'+(window.emSel===r[0]?'#f6f0fd':'transparent')+'"><div><b style="font-size:15px">'+hEsc(r[0])+'</b><br><span style="font-size:11px;background:'+bg+';color:'+c+';border-radius:8px;padding:1px 7px">Cross '+(TT==='B'?'up':'down')+' '+(g===0?(mn?'this candle':(wk?'this week':'today')):g+(u==='m'?(g===1?' candle':' candles'):u)+' ago \u00b7 holding')+'</span></div><div style="text-align:center;line-height:1.5">'+rmH(r,hr?MB+9:mn?SB+5:(wk?42:33))+vbH(r)+'</div><div style="text-align:right"><div style="font-size:15px;color:'+c+'">'+r[1]+'</div><div style="font-size:11px;color:'+c+'">EMA '+(A3?'50 '+(mn?r[E50I]:r[61]):G5?'200 '+r[GI+3]:'200 '+r[IE])+'</div><div style="font-size:12px;color:'+c+'">'+(x.d>=0?'+':'')+x.d.toFixed(1)+'%</div>'+pdH(r)+(G5?'<div style="font-size:11px;color:#6f6878">EMA50 '+r[GI+2]+' \u00b7 EMA200 '+r[GI+3]+'</div><div style="font-size:11px;color:#8a6200">\u2605 EMA50 crossed '+(TT==='B'?'above':'below')+' EMA200</div>':A3?'<div style="font-size:11px;color:#6f6878">EMA9 '+(mn?r[SB]:r[8])+' \u00b7 EMA21 '+(mn?r[SB+1]:r[9])+'</div><div style="font-size:11px;color:#8a6200">\u2605 EMA9 crossed '+(TT==='B'?'above':'below')+' 21 and 50</div>':'')+'</div></div>';});
 document.getElementById('stRows').innerHTML=rh;
 document.getElementById('stNote').textContent=(G5?'Long: EMA 50 crossed EMA 200 (golden cross = up, death cross = down) within the last 3 '+(mn?(['1-minute','15-minute','','','1-hour'][window.emTf]):(wk?'weekly':'daily'))+' candles. Slow and rare, meant for the long-term direction. ':'')+(A3?'All 3: today\'s daily candle opens beyond EMA 9, 21 and 50 and closes beyond all three, and EMA9 also crosses both EMA21 and EMA50 the same day. Very rare, so the list is usually empty. ':'')+(G5?'':(mn?(['1-minute','15-minute','','','1-hour'][window.emTf]):(wk?'Weekly':'Daily'))+' candle opens on one side of EMA 200 and closes on the other. Stays listed for up to 3 candles while every later candle keeps closing on the new side. Stocks with less than 200 candles of history are left out'+(mn?'.':' (weekly needs about 4 years).'));
 document.getElementById('stDet').innerHTML=emDet(window.emSel?(window.heatAll||[]).find(function(r){return r[0]===window.emSel;}):null,{A3:A3,G5:G5,GI:GI,IT:IT,wk:wk,mn:mn,hr:hr,SB:SB,E50I:E50I,MB:MB});document.getElementById('stBt').innerHTML='';placeDet(window.emSel);
}
function btSimple(sn,sw,an,ap,norm,side,H,unit,label){
 const sr=(sn>0)?sw/sn:null,sG=sn>=10?(sr>0.55?2:(sr<0.45?0:1)):-1;
 let aG=-1,up=null;
 if(an>0&&ap!=null&&norm!=null){up=side==='B'?norm:100-norm;aG=an>=10?(ap>up+2?2:(ap<up-2?0:1)):-1;}
 let v,ic,bg,tx;
 if(sG<0){v='Too few signals for this stock';ic='\u26aa';bg='#eeeaf2';tx='#4a4a5a';}
 else if(aG===0||sG===0){v='Weak';ic='\ud83d\udd34';bg='#fbe0e0';tx='#c52b2b';}
 else if((sG===2&&aG!==1)||(aG===2&&sG!==1)){v='Good';ic='\ud83d\udfe2';bg='#dff2e6';tx='#087b42';}
 else{v='Mixed';ic='\ud83d\udfe1';bg='#fff4d6';tx='#8a6200';}
 return '<div style="margin-top:10px;background:'+bg+';border-radius:10px;padding:9px 11px;color:'+tx+'"><div style="font-weight:700;font-size:15px">'+ic+' Past '+(side==='B'?'bullish':'bearish')+' signals: '+v+'</div>'+
  '<div style="font-size:13px;margin-top:3px">This stock: '+(sn>0?sw+' of '+sn+' right':'no past signal')+'</div>'+
  '<div style="font-size:13px">All stocks: '+(an>0&&ap!=null?Math.round(ap)+'% right (normal '+(up!=null?Math.round(up):'-')+'%)':'no data')+'</div></div>'+
  '<div style="font-size:11px;color:#6f6878;margin-top:4px">Right = price moved the signal way within '+H+' '+unit+'. Past results are not a promise.</div>';}
function btGenBox(d,kind,sym,side,label,unit,mt){
 if(!d||d.err)return '<div style="margin-top:'+mt+'px;font-size:12px;color:#6f6878">Past results not available'+(d&&d.err?' ('+hEsc(d.err)+')':'')+'</div>';
 const e=(((d.ps||{})[sym]||{})[kind]||{})[side]||[0,0],a=((d.agg||{})[kind]||{})[side]||[0,null];
 return btSimple(e[0],e[1],a[0],a[1],d.base,side,d.h,unit,label);}
async function mbtLoad(){const k=(window.mTf||0)+'|'+(window.mRule||0);window.mbt=window.mbt||{};const c=window.mbt[k];if(c&&Date.now()-c.t<150000)return;if(window.mbtBusy)return;window.mbtBusy=true;try{const r=await fetch('/minbt?tf='+[1,5,15,30][window.mTf||0]+'&rule='+(window.mRule||0),{cache:'no-store'});window.mbt[k]={t:Date.now(),d:r.ok?await r.json():null};}catch(e){window.mbt[k]={t:Date.now(),d:null};}window.mbtBusy=false;if(window.stMode==='min')stDraw();}
function mbtStock(s){const k=(window.mTf||0)+'|'+(window.mRule||0),c=(window.mbt||{})[k];if(!c||Date.now()-c.t>150000){mbtLoad();if(!c)return '<div style="margin-top:10px;font-size:12px;color:#6f6878">Loading past results\u2026</div>';}
 const B=window.stBase,side=s[B+2]||(efx(s)==='D'?'S':'B');return btGenBox(c.d,window.mRule===0?'c2':'c3',s[0],side,['1','5','15','30'][window.mTf||0]+'-min '+(window.mRule===0?'9/21':'9/21/50')+' candle','candles',10);}
async function eabtLoad(){if(window.eabt&&Date.now()-window.eabt.t<1800000)return;if(window.eabtBusy)return;window.eabtBusy=true;try{const r=await fetch('/emabt',{cache:'no-store'});if(r.ok)window.eabt={t:Date.now(),d:await r.json()};}catch(e){}window.eabtBusy=false;if(window.emSel&&window.stMode==='ema')emDraw();}
function emPick(sym){window.emSel=(window.emSel===sym?null:sym);emDraw();}
function emDet(s,o){
 if(!s)return '<div class="status" style="margin-top:6px">Tap a stock for details</div>';
 const c=(s[2]||0)>=0?'#087b42':'#c52b2b',sg=(s[2]||0)>=0?'+':'',f=function(v){return v==null?'\u2014':v.toFixed(1);},wk=o.wk,e50=o.hr?s[o.MB+5]:(o.mn?s[o.E50I]:(wk?s[65]:s[61])),e200=o.mn?s[o.MB]:(wk?s[66]:s[62]),v9=o.hr?s[o.MB+7]:(o.mn?s[o.SB]:s[8]),v21=o.hr?s[o.MB+8]:(o.mn?s[o.SB+1]:s[9]);
 let bt='';
 if(wk||o.mn)bt='<div style="margin-top:10px;font-size:12px;color:#6f6878">Past results are checked on 1 Day only</div>';
 else{const c_=window.eabt;if(!c_){eabtLoad();bt='<div style="margin-top:10px;font-size:12px;color:#6f6878">Loading past results\u2026</div>';}
  else{const kind=o.G5?'g':(o.A3?'c3':'c200'),side=o.G5?(s[o.GI]==='U'?'B':'S'):(o.A3?s[57]:s[o.IT]),lb=o.G5?'EMA 50/200':(o.A3?'9/21/50 candle':'EMA 200 candle');bt=btGenBox(c_.d,kind,s[0],side,lb,'days',10);}}
 return '<div style="background:#f4f1f8;border-radius:10px;padding:10px 12px;margin-top:8px"><div style="display:flex;justify-content:space-between;align-items:baseline"><span><b style="font-size:16px">'+hEsc(s[0])+'</b> '+cpBtn(s[0])+'</span><b style="font-size:18px;color:'+c+'">'+s[1].toFixed(2)+'</b></div>'+(s[2]==null?'':'<div style="font-size:13px;color:'+c+'">'+sg+s[2].toFixed(2)+' ('+sg+s[3].toFixed(2)+'%) vs previous close '+(s[7]==null?'':s[7].toFixed(2))+'</div>')+(s[123]==null?'':'<div style="font-size:12px;color:#6f6878">Previous day: <b style="color:'+(s[123]>=0?'#087b42':'#c52b2b')+'">'+(s[123]>=0?'+':'')+s[123].toFixed(2)+'%</b></div>')+
  '<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin-top:8px;font-size:12px"><div><span style="color:#6f6878">High</span><br>'+f(s[4])+'</div><div><span style="color:#6f6878">Low</span><br>'+f(s[5])+'</div><div><span style="color:#6f6878">EMA 9</span><br>'+f(v9)+'</div><div><span style="color:#6f6878">EMA 21</span><br>'+f(v21)+'</div></div><div style="font-size:12px;color:#6f6878;margin-top:6px">EMA 50 '+f(e50)+' \u00b7 EMA 200 '+f(e200)+'</div><div style="font-size:12px;color:#6f6878;margin-top:2px">Volume '+(s[6]==null?'\u2014':cvFmt(s[6]))+'</div>'+bsH(s)+bt+'</div>';}
function btBox(sym,side,mt){const d=window.btData,e=((d.ps||{})[sym]||{})[side];
 const nm=side==='B'?'bullish':'bearish',mv=side==='B'?'rose':'fell';
 if(!e||e[0]<1)return '<div style="margin-top:'+mt+'px;background:#f1f1f1;border-radius:10px;padding:9px 11px;font-size:12px;color:#6f6878">No past '+nm+' cross found for this stock</div>';
 const r=e[1]/e[0],k=e[0]<10?['#f1f1f1','#6f6878','\u2139\ufe0f']:(r>0.55?['#e8f6ee','#087b42','\u2705']:(r<0.45?['#fde8e8','#c52b2b','\u274c']:['#fff3cd','#8a6200','\u26a0\ufe0f']));
 return '<div style="margin-top:'+mt+'px;background:'+k[0]+';border-radius:10px;padding:9px 11px;font-size:13px;color:'+k[1]+'">'+k[2]+' After past '+nm+' crosses in this stock, price '+mv+' '+e[1]+' of '+e[0]+' times within 3 days</div>';}
const BTNOTE='<div style="font-size:11px;color:#6f6878;margin-top:4px">Few signals per stock, do not rely on this alone</div>';
function btEmx(side){const d=window.btData;if(!d||!d.rows)return '';let r=null,b=null;d.rows.forEach(function(x){if(x[0]===side&&x[1]==='emx'&&x[2]===3)r=x;});d.base.forEach(function(x){if(x[0]===3)b=x;});if(!r)return '';const up=side==='B'?(b?b[1]:50):(b?100-b[1]:50),ok=r[3]>=10&&r[4]>up+2,bad=r[3]>=10&&r[4]<up-2,bg=r[3]<10?'#eeeaf2':(ok?'#dff2e6':(bad?'#fbe0e0':'#fff4d6')),tx=r[3]<10?'#4a4a5a':(ok?'#087b42':(bad?'#c52b2b':'#8a6200'));return '<div style="margin-top:6px;background:'+bg+';border-radius:10px;padding:9px 11px;font-size:13px;color:'+tx+'">All stocks: when candle cross and EMA 9/21 cross came the same day, price moved the same way within 3 days '+Math.round(r[4])+'% of the time ('+r[3]+' signals; a normal day: '+Math.round(up)+'%)</div>';}
function btSide(s,side){const d=window.btData;
 const e=((d.ps||{})[s[0]]||{})[side]||[0,0];let r=null,b=null;(d.rows||[]).forEach(function(x){if(x[0]===side&&x[1]==='emx'&&x[2]===3)r=x;});(d.base||[]).forEach(function(x){if(x[0]===3)b=x;});
 return btSimple(e[0],e[1],r?r[3]:0,r?r[4]:null,b?b[1]:null,side,3,'days','EMA 9/21 candle');}
function btStock(s){const d=window.btData;if(!d||!d.ps)return '';if(window.stTf>=2&&window.stTf<=4)return '<div style="margin-top:10px;font-size:12px;color:#6f6878">Past results are checked on 1 Day only</div>';const B=window.stBase,side=s[B+2]||(efx(s)==='D'?'S':'B');return btSide(s,side);}
function btBoth(s){const d=window.btData;if(!d||!d.ps){btLoad();return '<div style="margin-top:10px;font-size:12px;color:#6f6878">Loading past cross results\u2026</div>';}
 return btSide(s,(s[2]==null||s[2]>=0)?'B':'S');}
function btDraw(){const el=document.getElementById('stBt');if(!el)return;el.innerHTML='';return;
 if(window.stMode!=='cross'){el.innerHTML='';return;}
 const d=window.btData;
 if(!d){el.innerHTML='<div class="status" style="margin-top:10px">Backtest loading\u2026</div>';return;}
 if(!d.n){el.innerHTML='<div class="status" style="margin-top:10px">Backtest: daily data still loading, check again in a few minutes</div>';return;}
 const g=function(s,k,h){for(let i=0;i<d.rows.length;i++){const r=d.rows[i];if(r[0]===s&&r[1]===k&&r[2]===h)return r;}return null;};
 const base=function(h){for(let i=0;i<d.base.length;i++)if(d.base[i][0]===h)return d.base[i];return null;};
 const cell=function(s,k,h){const r=g(s,k,h),b=base(h);if(!r)return '<td style="text-align:center;color:#aaa">\u2014</td>';const up=s==='B'?b[1]:100-b[1],ok=r[4]>up+2,c=ok?'#087b42':(r[4]<up-2?'#c52b2b':'#8a6200');return '<td style="text-align:center"><b style="color:'+c+'">'+Math.round(r[4])+'%</b><div style="font-size:10px;color:#6f6878">'+r[3]+' sig</div></td>';};
 let h='<div style="margin-top:12px;border-top:1px solid #eee;padding-top:8px"><div style="font-weight:700;font-size:13px;color:#4a1d8c">Backtest: past EMA 9/21 candle cross <span class="status">(1 Day, '+d.n+' stocks)</span></div>';
 h+='<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:6px"><tr style="color:#6f6878"><td></td><td style="text-align:center">1 day</td><td style="text-align:center">3 days</td><td style="text-align:center">5 days</td></tr>';
 [['B','emx','Bullish + EMA cross'],['B','all','Bullish'],['B','rsi','Bullish + RSI 51+'],['S','emx','Bearish + EMA cross'],['S','all','Bearish'],['S','rsi','Bearish + RSI 49-']].forEach(function(x){h+='<tr style="border-top:1px solid #f0eaf8"><td style="padding:4px 0;color:'+(x[0]==='B'?'#087b42':'#c52b2b')+'">'+x[2]+'</td>'+cell(x[0],x[1],1)+cell(x[0],x[1],3)+cell(x[0],x[1],5)+'</tr>';});
 h+='<tr style="border-top:1px solid #f0eaf8;color:#6f6878"><td style="padding:4px 0">Any day goes up</td>';[1,3,5].forEach(function(n){const b=base(n);h+='<td style="text-align:center">'+(b?Math.round(b[1])+'%':'\u2014')+'</td>';});h+='</tr></table>';
 h+='<div style="font-size:11px;color:#6f6878;margin-top:4px">Win % = price moved in the signal direction after N days. Green = clearly better than a normal day, red = worse. Past results are not a promise.</div></div>';
 el.innerHTML=h;}
async function btLoad(){const hd=window.heatD||{},now=Date.now();if(window.btBusy)return;const done=window.btData&&window.btData.n&&hd.dn!=null&&window.btN>=hd.dn;if(done)return;if(window.btT&&now-window.btT<60000&&window.btData)return;window.btBusy=true;window.btT=now;try{const r=await fetch('/backtest.json',{cache:'no-store'});if(r.ok){window.btData=await r.json();window.btN=window.btData.n;if(window.stSel||window.gPct||window.stMode==='cross'||window.stMode==='stocks')stDraw();if(window.heatSel)heatDraw();}}catch(e){}window.btBusy=false;}
window.brF=window.brF||'H';if(window.brV===undefined)window.brV=true;if(window.brG===undefined)window.brG=true;if(window.brS===undefined)window.brS=true;window.brSel=null;window.brP=window.brP||20;window.brN=window.brN||false;window.brT=window.brT||0;window.brVm=window.brVm||1.5;window.brE=window.brE||false;window.brEx=window.brEx||false;if(window.brF2===undefined)window.brF2=false;if(window.brM===undefined)window.brM=false;if(window.brX===undefined)window.brX=false;window.brPb=window.brPb||0;
function brDraw(){restoreDet();
 const hh=document.getElementById('stHdr');if(hh)hh.style.display='none';
 const bar=document.getElementById('stBar'),fl=document.getElementById('stFt'),tw=document.getElementById('stTf'),rw=document.getElementById('stRows');if(!bar||!rw)return;
 document.getElementById('stDyw').style.display='none';tw.style.display='none';tw.innerHTML='';
 const P=window.brP===50?50:20,B0=(window.heatD&&window.heatD.brk0)||150,hi=P===50?B0+3:B0,lo=P===50?B0+4:B0+1;
 document.getElementById('stTitle').innerHTML='Breakout <span class="status">F&amp;O stocks \u00b7 '+P+'-day high / low</span>';
 const f1=function(v){return v==null?'\u2014':v.toLocaleString('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1});};
 const n5=(window.heatD&&window.heatD.n50)?new Set(window.heatD.n50):null;
 const all=(window.heatAll||[]).filter(function(r){return r.length>B0+4&&r[hi]!=null&&r[lo]!=null&&r[1]!=null&&r[1]>0&&(!window.brN||!n5||n5.has(r[0]));}).map(function(r){const p=r[1],h=r[hi],l=r[lo],av=r[B0+2],vr=(av&&r[6])?r[6]/av:null;let k='';if(p>h)k='H';else if(p<l)k='L';else if(p>=h*0.98)k='N';return {r:r,k:k,h:h,l:l,vr:vr,ah:(p/h-1)*100,bl:(p/l-1)*100};});
 {const v0=all.map(function(x){return x.vr;}).filter(function(v){return v!=null&&v>0;}).sort(function(a,b){return a-b;});if(v0.length>=10){const md=v0[Math.floor(v0.length/2)];if(md>0)all.forEach(function(x){if(x.vr!=null)x.vr=x.vr/md;});}}
 const sel=function(k){return all.filter(function(x){if(x.k!==k)return false;if(window.brV&&!(x.vr!=null&&x.vr>=window.brVm))return false;if(window.brE){const e2=x.r[24];if(e2==null)return false;if(k==='L'?x.r[1]>=e2:x.r[1]<=e2)return false;}if(window.brEx){const a9=x.r[8],a21=x.r[9];if(a9==null||a21==null)return false;if(k==='L'?a9>=a21:a9<=a21)return false;}if(window.brS){const q=x.r,rg=(q[4]||0)-(q[5]||0);if(!(rg>0))return false;const ps=(q[1]-q[5])/rg;if(k==='L'?ps>0.3:ps<0.7)return false;}if(window.brF2){const pc=x.r[7];if(!(pc>0))return false;if(k==='L'?pc<x.l:pc>x.h)return false;}if(window.brM&&Math.abs(x.r[3]||0)<1)return false;if(window.brX&&(k==='L'?x.bl<-3:x.ah>3))return false;if(window.brPb){const pr=x.r[1];if(window.brPb===1&&pr>=500)return false;if(window.brPb===2&&(pr<500||pr>=2000))return false;if(window.brPb===3&&pr<2000)return false;}if(window.brG){const c=x.r[3]||0;if(k==='H'&&c<=0)return false;if(k==='L'&&c>=0)return false;if(k==='N'&&c<=0)return false;}return true;});};
 const nH=sel('H').length,nL=sel('L').length,nN=sel('N').length;
 bar.innerHTML='';fl.style.display='block';
 const ch=function(id,t,n){return '<button class="stchip'+(window.brF===id?' on':'')+'" onclick="window.brF=\''+id+'\';window.brSel=null;brDraw()">'+t+' '+n+'</button>';};
 const tg=function(on,t,js){return '<button class="stchip'+(on?' on':'')+'" onclick="'+js+';brDraw()">'+(on?'\u2713 ':'')+t+'</button>';};
 const cap=window.brT||0;
 const bestOn=!!(window.brV&&window.brVm>=2&&window.brG&&window.brS&&window.brE&&window.brEx&&window.brF2&&window.brM&&window.brX);
 window.brBest=function(){if(bestOn){window.brV=true;window.brVm=1.5;window.brG=true;window.brS=true;window.brE=false;window.brEx=false;window.brF2=false;window.brM=false;window.brX=false;}else{window.brV=true;window.brVm=2;window.brG=true;window.brS=true;window.brE=true;window.brEx=true;window.brF2=true;window.brM=true;window.brX=true;}};
 fl.innerHTML='<div style="display:flex;flex-wrap:wrap;gap:6px">'+ch('H','High',nH)+ch('L','Low',nL)+ch('N','Near',nN)+tg(bestOn,'Best','window.brBest()')+'</div><div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">'+tg(window.brV,'Vol '+window.brVm+'x','window.brV=true;window.brVm=(window.brVm===1.5?2:(window.brVm===2?3:1.5))')+tg(P===50,'50 days','window.brP=(window.brP===50?20:50)')+tg(window.brN,'Nifty 50','window.brN=!window.brN')+tg(!!window.brMore,'More ('+[window.brG,window.brS,window.brE,window.brEx,window.brF2,window.brM,window.brX,window.brPb>0,cap===10].filter(Boolean).length+')','window.brMore=!window.brMore')+'</div>'+(window.brMore?'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">'+tg(window.brG,'Day agrees','window.brG=!window.brG')+tg(window.brS,'Strong','window.brS=!window.brS')+tg(window.brE,'Above EMA200','window.brE=!window.brE')+tg(window.brEx,'EMA 9/21','window.brEx=!window.brEx')+tg(window.brF2,'Fresh today','window.brF2=!window.brF2')+tg(window.brM,'Move 1%+','window.brM=!window.brM')+tg(window.brX,'Within 3%','window.brX=!window.brX')+tg(window.brPb>0,['Any price','Under \u20b9500','\u20b9500\u20132000','Over \u20b92000'][window.brPb||0],'window.brPb=((window.brPb||0)+1)%4')+tg(cap===10,'Top 10','window.brT=(window.brT===10?0:10)')+'</div>':'');
 if(!(window.heatAll||[]).length){rw.innerHTML='<div class="status" style="padding:10px">Collecting stock prices\u2026</div>';return;}
 if(!all.length){const hd=window.heatD||{};rw.innerHTML='<div class="status" style="padding:10px">Loading daily candles '+(hd.dn||0)+'/'+(hd.dtot||'?')+'\u2026 ('+P+'-day high/low needs them)</div>';document.getElementById('stNote').textContent='';return;}
 let a=sel(window.brF).sort(function(x,y){return window.brF==='L'?x.bl-y.bl:y.ah-x.ah;});const tot=a.length;if(cap>0)a=a.slice(0,cap);
 let h='<div style="display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:4px;font-size:11px;color:#6f6878;padding:0 6px 4px"><span>Stock ('+a.length+(tot>a.length?' of '+tot:'')+')</span><span style="text-align:center">Volume</span><span style="text-align:right">Price</span></div>';
 if(!a.length)h+='<div class="status" style="padding:10px">No stock here right now.</div>';
 a.forEach(function(x){const r=x.r,up=(r[3]||0)>=0,cl=up?'#087b42':'#c52b2b',kc=x.k==='L'?'#c52b2b':(x.k==='H'?'#087b42':'#6f6878');
  const sub=window.brF==='L'?(Math.abs(x.bl).toFixed(2)+'% '+(x.bl<0?'below':'above')+' low '+f1(x.l)):(x.ah>=0?x.ah.toFixed(2)+'% above high '+f1(x.h):Math.abs(x.ah).toFixed(2)+'% under high '+f1(x.h));
  const vt=x.vr==null?'\u2014':x.vr.toFixed(2)+'x';const vc=(x.vr!=null&&x.vr>=1.5)?'#4a1d8c':'#6f6878';
  const on=window.brSel===r[0];
  h+='<div onclick="window.brSel=(window.brSel===this.dataset.s?null:this.dataset.s);brDraw()" data-s="'+hEsc(r[0])+'" style="padding:7px 6px;border-bottom:1px solid #eee;'+(on?'background:#efe8f8':'')+'"><div style="display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:4px;align-items:center"><span style="font-weight:700">'+hEsc(r[0])+'</span><span style="text-align:center;font-weight:700;color:'+vc+'">'+vt+'</span><span style="text-align:right;font-weight:700">'+f1(r[1])+'</span></div><div style="display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:4px;font-size:12px;margin-top:1px"><span style="color:'+kc+';grid-column:1/3">'+sub+'</span><span style="text-align:right;color:'+cl+'">'+((r[3]>=0?'+':'')+(r[3]==null?'\u2014':r[3].toFixed(2)))+'%</span></div>';
  if(on){const g=function(l,v){return '<div><div style="font-size:11px;color:#6f6878">'+l+'</div><div style="font-weight:700">'+v+'</div></div>';};
   h+='<div style="margin-top:8px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px 8px">'+g(P+'-day high',f1(x.h))+g(P+'-day low',f1(x.l))+g('Volume',x.vr==null?'\u2014':x.vr.toFixed(2)+'x normal')+g('Day high',f1(r[4]))+g('Day low',f1(r[5]))+g('Prev close',f1(r[7]))+'</div><div style="margin-top:6px"><button class="stchip" onclick="event.stopPropagation();try{navigator.clipboard.writeText(\''+hEsc(r[0])+'\');}catch(e){}">Copy</button></div>';}
  h+='</div>';});
 rw.innerHTML=h;
 document.getElementById('stNote').textContent='High = price above the highest price of the previous '+P+' trading days. Low = below the lowest. Near = within 2% under the high. Best = all strict filters on at once (fewest, strongest). Tap again to go back. Vol = stock\u2019s volume vs its own average, compared with the typical stock (tap to cycle 1.5x, 2x, 3x). Above EMA200 = price above the daily EMA 200 (below for Low). EMA 9/21 = daily EMA 9 above EMA 21 (below for Low). Day agrees = High/Near only if up today, Low only if down today. Strong = price in the top 30% of today\u2019s range (bottom 30% for Low). Fresh today = yesterday\u2019s close was still inside the range, so the break happened today. Move 1%+ = day change of at least 1%. Within 3% = not already stretched more than 3% past the level. Price = cycles through price bands. Not advice.';
}
function stDraw(){restoreDet();if(window.stMode==='stocks'){const t0=document.getElementById('stTf');if(t0){t0.style.display='none';t0.innerHTML='';}}
 if(window.stMode==='cross'){btDraw();btLoad();}else{const e0=document.getElementById('stBt');if(e0)e0.innerHTML='';}
 if(window.stMode==='ema'){emDraw();return;}
 if(window.stMode==='brk'){brDraw();return;}
 const MIN=window.stMode==='min';if(!MIN&&window.stTf>=5)window.stTf=0;if(MIN){window.stTf=5+(window.mTf||0);if(window.mRule==null)window.mRule=0;if(window._minInit==null){window._minInit=1;window.stCr=1;}}
 {const hh=document.getElementById('stHdr');if(hh){hh.style.display='grid';const cx=window.stMode==='cross'||MIN;hh.style.gridTemplateColumns=cx?'1fr 1fr 1.15fr':'1.3fr 1fr 1fr';hh.innerHTML=cx?'<span>Stock</span><span style="text-align:center">RSI \u00b7 MACD \u00b7 Vol</span><span style="text-align:right">Price</span>':'<span>Stock</span><span style="text-align:right">Price</span><span style="text-align:right">Day range</span>';}}
 const bar=document.getElementById('stBar');if(!bar||(window.stMode!=='stocks'&&window.stMode!=='cross'&&!MIN))return;
 let all=(((window.stMode==='cross'||MIN)?window.heatAll:window.heatRows)||[]).slice(),fs=window.stFlt,days=((window.stMode==='cross'||MIN)?3:window.stDays);if(MIN&&window.mRule===0){const b0=75+8*(window.stTf-5),b2=107+3*(window.stTf-5);all=all.map(function(r){const q=r.slice();q[b0+2]=r[b2];q[b0+3]=r[b2+1];q[b0+4]=r[b2+2];return q;});}
 let up=0,dn=0;all.forEach(function(r){if(r[3]==null)return;if(r[3]>=0)up++;else dn++;});const tot=Math.max(1,up+dn);
 bar.innerHTML=all.length?'<div style="display:flex;height:22px;border-radius:4px;overflow:hidden;font-size:12px;font-weight:700;color:#fff"><div style="background:#087b42;width:'+(up/tot*100).toFixed(1)+'%;padding:3px 8px;white-space:nowrap;overflow:hidden;min-width:104px;box-sizing:border-box">Up '+up+' \u00b7 Buy '+Math.round(up/Math.max(1,up+dn)*100)+'%</div><div style="background:#c52b2b;flex:1;padding:3px 8px;text-align:right;white-space:nowrap;overflow:hidden;min-width:112px;box-sizing:border-box">Down '+dn+' \u00b7 Sell '+Math.round(dn/Math.max(1,up+dn)*100)+'%</div></div>':'<div class="status">'+(window.heatErr?hEsc(window.heatErr):'Collecting stock prices\u2026')+'</div>';
 const cm=window.stMode==='cross'||MIN;document.getElementById('stTitle').innerHTML=MIN?'Minute <span class="status">F&amp;O stocks \u00b7 '+['1','5','15','30'][window.stTf-5]+'-minute candle, EMA '+(window.mRule===0?'9/21':'9/21/50')+(window.gPct?' \u00b7 '+gTxt()+' only':'')+'</span>':cm?'Intraday <span class="status">F&amp;O stocks \u00b7 candle crossing EMA 9/21'+(window.stTf===0&&window.gPct?' \u00b7 '+gTxt()+' only':'')+'</span>':'Stocks <span class="status">Nifty 50</span>';
 const TFN=['1 Day','2 Hour','3 Day','1 Week','1 Month','1 Min','5 Min','15 Min','30 Min'],TFB=[8,12,20,16,67,75,83,91,99];window.stBase=cm?TFB[window.stTf]:8;const EI=[24,25,27,26,24,24,24,24,24][window.stTf];const tfw=document.getElementById('stTf');if(cm){let th='';TFN.forEach(function(n,i){if(MIN?i<5:(i===1||i>=5))return;th+='<button class="stchip'+(i===window.stTf?' on':'')+'" onclick="'+(MIN?'window.mTf='+(i-5):'window.stTf='+i)+';window.stSel=null;stDraw()">'+n+'</button>';});tfw.innerHTML=th;tfw.style.display='';tfw.classList.remove('eq5');tfw.classList.add('eq4');}else{tfw.style.display='none';tfw.classList.remove('eq4');tfw.classList.remove('eq5');}
 const B=window.stBase;const ft=document.getElementById('stFt');ft.style.display='flex';let h='';if(MIN){[['Cross Up',1],['Cross Dn',2]].forEach(function(p){h+='<button class="stchip'+(p[1]===window.stCr?' on':'')+'" onclick="window.stCr='+(p[1]===window.stCr?0:p[1])+';stDraw()">'+p[0]+'</button>';});[['9/21',0],['9/21/50',1]].forEach(function(p){h+='<button class="stchip'+(p[1]===window.mRule?' on':'')+'" onclick="window.mRule='+p[1]+';stDraw()">'+p[0]+'</button>';});h+=gChips();}else if(cm){['Both','Bull','Bear','EMA + Can','EMA only'].forEach(function(n,i){if(i===0)return;h+='<button class="stchip'+(i===window.stCr?' on':'')+'" onclick="window.stCr='+i+';stDraw()">'+n+'</button>';});if(window.stTf===0)h+=gChips();}else ST_F.forEach(function(n,i){h+='<button class="stchip'+(i===fs?' on':'')+'" onclick="stFs('+i+')">'+n+'</button>';});ft.innerHTML=h;ft.style.flexWrap=cm?'wrap':'nowrap';ft.style.whiteSpace=cm?'normal':'nowrap';if(cm)ft.classList.add('eq4');else ft.classList.remove('eq4');
 const cr=cm||fs>=6;document.getElementById('stDyw').style.display=(!cm&&fs>=6)?'flex':'none';
 let dh='';[1,3,5].forEach(function(n){dh+='<button class="stchip'+(n===days?' on':'')+'" style="padding:3px 9px;font-size:12px" onclick="stDaysSet('+n+')">'+n+' candle'+(n===1?'':'s')+'</button>';});document.getElementById('stDy').innerHTML=dh;
 let a=all.slice();
 if(MIN)mbtLoad();else if(window.stMode==='cross'||window.stMode==='stocks')btLoad();
 if(MIN&&window.gPct){const kk=(window.mTf||0)+'|'+(window.mRule||0),cc=(window.mbt||{})[kk];if(!cc){mbtLoad();a=[];window.gPctMsg='Loading past results\u2026';}else{const dd=cc.d||{},kind=window.mRule===0?'c2':'c3';window.gPctMsg='';a=a.filter(function(r){const sd=r[B+2]||(efx(r)==='D'?'S':'B');if(sd!=='B'&&sd!=='S')return false;const e=((((dd.ps||{})[r[0]]||{})[kind]||{})[sd])||[0,0];return e[0]>=GOOD_MIN&&e[1]/e[0]>=gPctV();});}}else if(window.stMode==='cross'&&window.stTf===0&&window.gPct){const dd=window.btData;if(!dd||!dd.ps){btLoad();a=[];window.gPctMsg='Loading past results\u2026';}else{window.gPctMsg='';a=a.filter(function(r){const sd=r[B+2]||(efx(r)==='D'?'S':'B');if(sd!=='B'&&sd!=='S')return false;const e=((dd.ps||{})[r[0]]||{})[sd]||[0,0];return e[0]>=GOOD_MIN&&e[1]/e[0]>=gPctV();});}}else window.gPctMsg='';
 const byP=function(x,y){return (y[3]==null?-99:y[3])-(x[3]==null?-99:x[3]);};
 if(fs===0)a.sort(byP);
 if(fs===1)a=a.filter(function(r){return r[3]!=null&&r[3]>0;}).sort(byP);
 if(fs===2)a=a.filter(function(r){return r[3]!=null&&r[3]<0;}).sort(function(x,y){return x[3]-y[3];});
 if(fs===3)a=a.filter(function(r){return stPos(r)>=0.8;}).sort(function(x,y){return stPos(y)-stPos(x);});
 if(fs===4)a=a.filter(function(r){return stPos(r)<=0.2;}).sort(function(x,y){return stPos(x)-stPos(y);});
 if(fs===5)a.sort(function(x,y){return (y[6]||0)-(x[6]||0);});
 if(fs===6)a=a.filter(function(r){return r[10]==='B'&&r[11]!=null&&r[11]<days;}).sort(function(x,y){return x[11]-y[11];});
 if(fs===7)a=a.filter(function(r){return r[10]==='S'&&r[11]!=null&&r[11]<days;}).sort(function(x,y){return x[11]-y[11];});
 if(cm&&window.stE){a=a.filter(function(r){return r[EI]!=null&&(window.stE===1?r[1]>r[EI]:r[1]<r[EI]);});}
 if(cm&&window.stCr===4){a=a.filter(function(r){const f=efx(r);return r[B]!=null&&r[B+1]!=null&&(f==='U'||f==='D');}).sort(function(x,y){return (y[3]||0)-(x[3]||0);});}
 else if(cm){a=a.filter(function(r){const hold=r[B]!=null&&r[B+1]!=null&&(r[B+2]==='B'?r[1]>Math.max(r[B],r[B+1]):r[1]<Math.min(r[B],r[B+1]));return r[B+2]&&r[B+3]!=null&&r[B+3]<(window.stTf>=5?5:days)&&hold&&(window.stCr===0||(window.stCr===3?((window.stTf>=5||r[B+3]===0)&&emxOk(r)):(window.stCr===1?r[B+2]==='B':r[B+2]==='S')));}).sort(function(x,y){return x[B+3]-y[B+3]||(y[3]||0)-(x[3]||0);});}
 let rh='';
 if(!a.length&&((MIN&&window.gPct)||(window.stMode==='cross'&&window.stTf===0&&window.gPct)))rh='<div class="status" style="padding:10px">'+(window.gPctMsg||'No stock here has a '+gTxt()+' past record right now (needs at least '+GOOD_MIN+' past signals and a live cross).')+'</div>';else if(!a.length)rh='<div class="status" style="padding:10px">'+(all.length?(cm?((window.stCr===3||window.stCr===4)&&window.heatD&&window.heatD.dn>=window.heatD.dtot&&!(window.stTf===1&&window.heatD.h2n===0)?(window.stCr===4?'No stock has an EMA 9/21 cross right now':'No stock has both signals now'):window.heatD&&window.heatD.dn<window.heatD.dtot?'Daily candles loading\u2026 '+window.heatD.dn+'/'+window.heatD.dtot:(window.stTf===1&&window.heatD&&window.heatD.h2n===0?'2-hour candles loading\u2026':(cm&&window.stE&&!all.some(function(r){return r[EI]!=null;})?'EMA 200 needs more history than is loaded for this timeframe (works on 1 Day)':'No EMA 9/21 candle cross in this period'))):'No stock matches right now'):'Collecting stock prices\u2026')+'</div>';
const hd=function(t,n){return '<div style="font-weight:700;font-size:13px;margin:10px 4px 2px;color:#4a1d8c">'+t+' ('+n+')</div>';};
 const rowH=function(r){const c=(r[2]||0)>=0?'#087b42':'#c52b2b',p=stPos(r)*100;let bd='';
  if(cm&&window.stCr===4){const f=efx(r),up=f==='U';bd='<br><span style="font-size:11px;background:'+(up?'#dff2e6':'#fbe0e0')+';color:'+(up?'#087b42':'#c52b2b')+';border-radius:8px;padding:1px 7px">EMA9 crossed '+(up?'above':'below')+' 21 now</span>';if(r[B+2]&&r[B+3]===0)bd+='<br><span style="font-size:11px;background:#fff3cd;color:#8a6200;border-radius:8px;padding:1px 7px">\u2605 '+(r[B+2]==='B'?'Bullish':'Bearish')+' candle cross too</span>';}
  const T=r[B+2],G=r[B+3];if(window.stCr!==4&&T&&G!=null&&G<5){const bg=T==='B'?'#dff2e6':'#fbe0e0',tx=T==='B'?'#087b42':'#c52b2b',u=cm?['d','bar','bar','w','mo','mi','mi','mi','mi'][window.stTf]:'d';bd='<br><span style="font-size:11px;background:'+bg+';color:'+tx+';border-radius:8px;padding:1px 7px">'+(T==='B'?'Bullish':'Bearish')+' candle '+(G===0?(cm&&(window.stTf===1||window.stTf===2)?'now':(cm&&window.stTf===3?'this week':(cm&&window.stTf===4?'this month':(cm&&window.stTf>=5?'this candle':'today')))):G+(u==='bar'?' bars ago':(u==='mo'?' months ago':(u==='mi'?(G===1?' candle ago':' candles ago'):u+' ago'))))+'</span>'+(cm&&window.stTf>=5?cndSt(G):'');if(cm&&(G===0||window.stTf>=5)&&emxOk(r))bd+='<br><span style="font-size:11px;background:#fff3cd;color:#8a6200;border-radius:8px;padding:1px 7px">\u2605 EMA9 crossed '+(T==='B'?'above':'below')+((window.stTf>=5&&window.mRule!==0)?' 21 and 50 too':' 21 too')+'</span>';}
  
  return '<div onclick="stPick(this.dataset.s)" data-s="'+hEsc(r[0])+'" style="display:grid;grid-template-columns:'+(cm?'1fr 1fr 1.15fr':'1.3fr 1fr 1fr')+';gap:4px;align-items:center;padding:7px 6px;border-bottom:1px solid #eee;cursor:pointer;background:'+(window.stSel===r[0]?'#f6f0fd':'transparent')+'"><div><b>'+hEsc(r[0])+'</b>'+bd+((cm||window.stMode==='stocks')?pastB(r,B):'')+'</div>'+(cm?'<div style="text-align:center;line-height:1.5">'+rmH(r,[33,36,39,42,72,80,88,96,104][window.stTf])+vbH(r)+'</div>':'')+'<div style="text-align:right"><span style="color:'+c+'">'+r[1].toFixed(1)+'</span>'+(cm&&r[B]!=null&&r[B+1]!=null?(function(){const L=function(n,e){const d=(r[1]/e-1)*100;return '<br><span style="font-size:10.5px;color:#6f6878">'+n+' <span style="color:'+(d>=0?'#087b42':'#c52b2b')+'">'+e.toFixed(1)+'</span> <b style="color:'+(d>=0?'#087b42':'#c52b2b')+'">'+(d>=0?'+':'')+d.toFixed(1)+'%</b></span>';};return L('EMA9',r[B])+L('EMA21',r[B+1])+((window.stTf>=5&&window.mRule!==0&&r[119+window.stTf-5]!=null)?L('EMA50',r[119+window.stTf-5]):'')+(r[[48,49,50,51,51][window.stTf]]!=null?L('Pivot',r[[48,49,50,51,51][window.stTf]]):'');})():'')+'<br><span style="font-size:11px;color:'+c+'">'+(r[3]==null?'\u2014':(r[3]>=0?'+':'')+r[3].toFixed(2)+'%')+'</span>'+pdH(r)+'</div>'+(cm?'':'<div style="height:6px;background:#eee;border-radius:3px;position:relative"><span style="position:absolute;left:'+p.toFixed(0)+'%;top:-2px;width:3px;height:10px;background:'+c+';border-radius:1px;transform:translateX(-50%)"></span></div>')+'</div>';};
 if(cm&&window.stCr===4){const tb=a.filter(function(r){return efx(r)==='U';}),ts=a.filter(function(r){return efx(r)==='D';});if(tb.length){rh+=hd('EMA9 crossed above EMA21',tb.length);tb.forEach(function(r){rh+=rowH(r);});}if(ts.length){rh+=hd('EMA9 crossed below EMA21',ts.length);ts.forEach(function(r){rh+=rowH(r);});}}
 else if(cm){const tb=a.filter(function(r){return r[B+2]==='B';}),ts=a.filter(function(r){return r[B+2]==='S';});if(tb.length){rh+=hd('Bullish: crossed above EMA '+((window.stTf>=5&&window.mRule!==0)?'9/21/50':'9/21')+' and holding',tb.length);tb.forEach(function(r){rh+=rowH(r);});}if(ts.length){rh+=hd('Bearish: crossed below EMA '+((window.stTf>=5&&window.mRule!==0)?'9/21/50':'9/21')+' and holding',ts.length);ts.forEach(function(r){rh+=rowH(r);});}}
 else if(false){const tb=a.filter(function(r){return r[10]==='B'&&r[11]===0;}),ts=a.filter(function(r){return r[10]==='S'&&r[11]===0;});
  rh='';if(tb.length||ts.length){rh+=hd('Crossed today \u2013 Bullish EMA 9/20',tb.length);tb.forEach(function(r){rh+=rowH(r);});rh+=hd('Crossed today \u2013 Bearish EMA 9/20',ts.length);ts.forEach(function(r){rh+=rowH(r);});rh+=hd('All stocks',a.length);}
  a.forEach(function(r){rh+=rowH(r);});}
 else a.forEach(function(r){rh+=rowH(r);});
 if(!a.length&&cm&&window.stTf>=5&&window.heatD&&(window.heatD.m1err||!window.heatD.m1n))rh='<div class="status" style="padding:10px">'+(window.heatD.m1err?'Minute data error: '+hEsc(window.heatD.m1err):''+(['1','5','15','30'][window.stTf-5]+'-minute')+' candles loading\u2026')+'</div>';
 document.getElementById('stRows').innerHTML=rh;
 const s=window.stSel?all.find(function(r){return r[0]===window.stSel;}):null,dt=document.getElementById('stDet');
 if(s){const c=(s[2]||0)>=0?'#087b42':'#c52b2b',sg=(s[2]||0)>=0?'+':'',v9=window.stTf>=5?s[B]:s[8],v21=window.stTf>=5?s[B+1]:s[9],v50=(window.stTf>=5&&window.mRule!==0)?s[119+window.stTf-5]:null;
  dt.innerHTML='<div style="background:#f4f1f8;border-radius:10px;padding:10px 12px;margin-top:8px"><div style="display:flex;justify-content:space-between;align-items:baseline"><span><b style="font-size:16px">'+hEsc(s[0])+'</b> '+cpBtn(s[0])+'</span><b style="font-size:18px;color:'+c+'">'+s[1].toFixed(2)+'</b></div>'+(s[2]==null?'':'<div style="font-size:13px;color:'+c+'">'+sg+s[2].toFixed(2)+' ('+sg+s[3].toFixed(2)+'%) vs previous close '+(s[7]==null?'':s[7].toFixed(2))+'</div>')+(s[123]==null?'':'<div style="font-size:12px;color:#6f6878">Previous day: <b style="color:'+(s[123]>=0?'#087b42':'#c52b2b')+'">'+(s[123]>=0?'+':'')+s[123].toFixed(2)+'%</b></div>')+
   '<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin-top:8px;font-size:12px"><div><span style="color:#6f6878">High</span><br>'+(s[4]==null?'\u2014':s[4].toFixed(1))+'</div><div><span style="color:#6f6878">Low</span><br>'+(s[5]==null?'\u2014':s[5].toFixed(1))+'</div><div><span style="color:#6f6878">EMA 9</span><br>'+(v9==null?'\u2014':v9.toFixed(1))+'</div><div><span style="color:#6f6878">EMA 21</span><br>'+(v21==null?'\u2014':v21.toFixed(1))+'</div></div><div style="font-size:12px;color:#6f6878;margin-top:6px">'+(v50!=null?'EMA 50 '+v50.toFixed(1)+' \u00b7 ':'')+'Volume '+(s[6]==null?'\u2014':cvFmt(s[6]))+'</div>'+bsH(s)+(window.stTf>=5?mbtStock(s):btStock(s))+'</div>';
 }else dt.innerHTML='<div class="status" style="margin-top:6px">Tap a stock for details</div>';placeDet(window.stSel);
 let nt='';if(cr){nt=(cm&&window.stTf>=5)?(['1','5','15','30'][window.stTf-5]+'-minute')+' candle crossing EMA '+(window.mRule===0?'9 and 21':'9, 21 and 50')+' (opens below and closes above '+(window.mRule===0?'both':'all three')+' = bullish; opens above and closes below '+(window.mRule===0?'both':'all three')+' = bearish). Second signal: EMA9 crossing '+(window.mRule===0?'21':'both 21 and 50')+' within the last 5 candles. A stock stays in the list for up to 5 candles after the cross, only while the price is still beyond the lines. Uses the last few days of candles, so it works from the open. Refreshes about every 3 minutes.':((cm?['Daily','2-hour','3-day','Weekly','Monthly','1-minute','5-minute','15-minute','30-minute'][window.stTf]:'Daily')+' candle crossing both EMA 9 and EMA 21 (opens below and closes above both = bullish; opens above and closes below both = bearish). A stock stays in the list for up to 3 candles after the cross, only while the price is still beyond both lines.');if(window.heatD&&window.heatD.dtot&&window.heatD.dn<window.heatD.dtot&&!window.heatD.dday)nt+=' Loading daily candles '+window.heatD.dn+'/'+window.heatD.dtot+'\u2026';}
 document.getElementById('stNote').textContent=nt;
}
function cndSt(G){const n=[1,5,15,30][window.stTf-5];if(!n)return '';const d=new Date(Date.now()+(new Date().getTimezoneOffset()+330)*60000),m=d.getHours()*60+d.getMinutes()+d.getSeconds()/60;
 if(G>=1||m<555||m>=930)return '<br><span style="font-size:11px;background:#e6f4ea;color:#0b6b35;border-radius:8px;padding:1px 7px">\u2705 candle closed</span>';
 const cl=Math.min(555+(Math.floor((m-555)/n)+1)*n,930),left=Math.ceil(cl-m);
 return '<br><span style="font-size:11px;background:#fff3cd;color:#8a6200;border-radius:8px;padding:1px 7px">\u23f3 still forming \u00b7 closes in '+left+' min</span>';}
function efx(r){return r[window.stTf>=5?(window.stTf-5)*8+79:(window.stTf===4?71:53+window.stTf)];}
function emxOk(r){const f=efx(r),t=r[window.stBase+2];return (t==='B'&&f==='U')||(t==='S'&&f==='D');}
function stFs(i){window.stFlt=i;window.stSel=null;stDraw();}
function stDaysSet(n){window.stDays=n;window.stSel=null;stDraw();}
try{let m0='nifty';try{m0=localStorage.getItem('mode')||'nifty';}catch(x){}if(m0!=='stocks'&&m0!=='cross'&&m0!=='ema'&&m0!=='min'&&m0!=='brk')m0='nifty';document.addEventListener('DOMContentLoaded',function(){setMode(m0);});}catch(e){}
function navGo(id){
 if(id==='top'){window.scrollTo({top:0,behavior:'smooth'});return;}
 const e=document.getElementById(id);if(!e)return;
 if(e.classList.contains('cl')){const h=e.querySelector('h2');if(h)h.click();}
 else if(id==='pSw'){const b=document.getElementById('swB');if(b&&b.style.display==='none'&&typeof swTog==='function')swTog();}
 setTimeout(function(){e.scrollIntoView({behavior:'smooth',block:'start'});},60);
}
load();setInterval(load,5000);

(function(){const ORD=['nifty','stocks','cross','min','ema','brk'];let sx=0,sy=0,st=0,ok=false;
function hs(el){while(el&&el!==document.body){if(el.scrollWidth>el.clientWidth+4){const o=getComputedStyle(el).overflowX;if(o==='auto'||o==='scroll')return true;}el=el.parentElement;}return false;}
document.addEventListener('touchstart',function(e){if(e.touches.length!==1){ok=false;return;}const t=e.touches[0];sx=t.clientX;sy=t.clientY;st=Date.now();ok=!hs(e.target)&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName);},{passive:true});
document.addEventListener('touchend',function(e){if(!ok)return;ok=false;const t=e.changedTouches[0],dx=t.clientX-sx,dy=t.clientY-sy;if(Date.now()-st>700||Math.abs(dx)<70||Math.abs(dx)<Math.abs(dy)*1.6)return;
 let k=ORD.indexOf(window.stMode);if(k<0)return;k+=dx<0?1:-1;if(k<0||k>=ORD.length)return;setMode(ORD[k]);try{window.scrollTo(0,0);}catch(x){}},{passive:true});})();
</script>
</body>
</html>"""


def number(value):
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def num_or_none(value):
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


LTP_KEYS = ("last_trade_price", "ltp", "last_price", "last_traded_price", "lp")
VOL_KEYS = ("volume_today", "volume", "vol", "total_volume", "traded_volume", "total_traded_volume")
IV_KEYS = ("iv", "implied_volatility", "impliedVolatility")


def pick(leg, keys):
    for k in keys:
        v = leg.get(k)
        if v is not None:
            return v
    return None


def leg_info(leg):
    """OI is known to exist; price/volume/IV are read only if the response has them."""
    if not isinstance(leg, dict):
        return {"oi": 0.0, "ltp": None, "vol": None, "iv": None, "pc": None, "poi": None, "bq": None, "aq": None}
    ltp = num_or_none(pick(leg, LTP_KEYS))
    return {
        "oi": number(leg.get("open_interest")),
        "ltp": ltp / 100 if ltp is not None else None,  # SAHI prices are in paise
        "vol": num_or_none(pick(leg, VOL_KEYS)),
        "iv": num_or_none(pick(leg, IV_KEYS)),
        "pc": (lambda v: v / 100 if v is not None else None)(num_or_none(leg.get("prev_close_price"))),
        "poi": num_or_none(leg.get("prev_open_interest")),
        "bq": num_or_none(leg.get("top_bid_qty")),
        "aq": num_or_none(leg.get("top_ask_qty")),
    }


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


def find_method(obj, *keywords):
    for name in dir(obj):
        if name.startswith("_"):
            continue
        low = name.lower()
        if all(k in low for k in keywords):
            attr = getattr(obj, name, None)
            if callable(attr):
                return attr
    return None


def flex_call(func, first, **named):
    sig = inspect.signature(func)
    positional = [p for p in sig.parameters.values()
                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    args = [first] if positional else []
    kwargs = {k: v for k, v in named.items() if k in sig.parameters}
    return func(*args, **kwargs)


def extract_expiries(data):
    if isinstance(data, dict):
        for key in ("expiries", "expiry_dates", "expiry", "data", "result"):
            if key in data:
                return extract_expiries(data[key])
        return []
    if isinstance(data, list):
        out = []
        for item in data:
            if isinstance(item, dict):
                for key in ("expiry", "expiry_date", "date", "value"):
                    if key in item:
                        out.append(item[key])
                        break
            else:
                out.append(item)
        return out
    return []


def chain_key(chain):
    return str(chain.get("expiry"))


exp_cache = {"list": [], "at": 0.0}


def fetch_chains(api):
    """Nearest expiry always; later expiries (up to EXTRA_EXPIRIES) if the SDK allows it."""
    chain0 = api.get_option_chain(UNDERLYING_ID)
    chains = [chain0]
    if not EXTRA_EXPIRIES or not extra_state["enabled"]:
        return chains
    try:
        sig = inspect.signature(api.get_option_chain)
        exp_param = next((n for n in sig.parameters if "expir" in n.lower()), None)
        exp_fn = find_method(api, "expir")
        if not exp_param or not exp_fn:
            raise RuntimeError("SDK has no expiry parameter or method")
        k0 = chain_key(chain0)
        if not exp_cache["list"] or time.time() - exp_cache["at"] > 600:
            exp_cache["list"] = extract_expiries(flex_call(exp_fn, UNDERLYING_ID))
            exp_cache["at"] = time.time()
        wanted = exp_cache["list"][:EXTRA_EXPIRIES + 1]

        def one(e):
            try:
                return api.get_option_chain(UNDERLYING_ID, **{exp_param: e})
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(one, wanted))
        seen = {k0}
        for c in results:
            if c and (c.get("strikes") or []) and chain_key(c) not in seen:
                seen.add(chain_key(c))
                chains.append(c)
        if len(chains) < 2:
            raise RuntimeError("no second expiry found")
        extra_state["fails"] = 0
        extra_state["note"] = ""
    except Exception as exc:
        exp_cache["list"] = []
        extra_state["fails"] += 1
        extra_state["note"] = f"Extra expiry unavailable: {type(exc).__name__}: {exc}"[:200]
        if extra_state["fails"] >= 5:
            extra_state["enabled"] = False  # stop trying until restart
    return chains


def max_pain(parsed):
    best = None
    for k in (r["strike"] for r in parsed):
        pain = sum(max(0.0, k - r["strike"]) * r["ce_oi"] + max(0.0, r["strike"] - k) * r["pe_oi"]
                   for r in parsed)
        if best is None or pain < best[1]:
            best = (k, pain)
    return best[0] if best else None


def process_chain(chain, key, now):
    st = store.setdefault(key, {"history": [], "baseline": None, "pcr": [], "pcr_base": None})
    history = st["history"]

    raw_ltp = number(chain.get("last_price"))
    # Sahi prices and strikes are paise; dashboard displays rupees.
    spot = raw_ltp / 100 if raw_ltp else None

    parsed = []
    snapshot = {}
    ce_total = 0.0
    pe_total = 0.0

    for item in chain.get("strikes") or []:
        strike = number(item.get("strike")) / 100
        if not strike:
            continue
        ce = leg_info(item.get("ce"))
        pe = leg_info(item.get("pe"))
        ce_total += ce["oi"]
        pe_total += pe["oi"]
        strike_key = str(int(strike)) if strike.is_integer() else str(strike)
        snapshot[strike_key] = {"ce": ce["oi"], "pe": pe["oi"], "cp": ce["ltp"], "pp": pe["ltp"]}
        parsed.append({
            "strike": strike, "ce_oi": ce["oi"], "pe_oi": pe["oi"],
            "ce_ltp": ce["ltp"], "pe_ltp": pe["ltp"],
            "ce_vol": ce["vol"], "pe_vol": pe["vol"],
            "ce_iv": ce["iv"], "pe_iv": pe["iv"],
            "ce_pc": ce["pc"], "pe_pc": pe["pc"],
            "ce_poi": ce["poi"], "pe_poi": pe["poi"],
            "ce_bq": ce["bq"], "pe_bq": pe["bq"],
            "ce_aq": ce["aq"], "pe_aq": pe["aq"],
        })

    # --- Day baseline: first snapshot of the IST day for this expiry ---
    now_ist = datetime.now(IST)
    today = now_ist.strftime("%Y-%m-%d")
    minutes_now = now_ist.hour * 60 + now_ist.minute
    after_open = minutes_now >= 9 * 60 + 15
    late = (minutes_now - (9 * 60 + 15)) > 2   # service started noticeably after 09:15
    base = st["baseline"]
    if base is not None and base["date"] != today:
        base = st["baseline"] = None
    if base is None and after_open:
        base = st["baseline"] = {"date": today, "time": now_ist.strftime("%H:%M"),
                                 "ce": ce_total, "pe": pe_total, "late": late,
                                 "snap": snapshot}
    gr = st.get("gross")
    if gr is None or gr["date"] != today:
        gr = st["gross"] = {"date": today, "s": {}}
    if base is not None and history and base["snap"] is not snapshot:
        prev_snap = history[-1][1]
        for k_, cur_ in snapshot.items():
            p_ = prev_snap.get(k_)
            if not p_:
                continue
            g_ = gr["s"].setdefault(k_, [0, 0, 0, 0])
            d_ = cur_["ce"] - p_["ce"]
            if d_ > 0:
                g_[0] += d_
            elif d_ < 0:
                g_[1] += d_
            d_ = cur_["pe"] - p_["pe"]
            if d_ > 0:
                g_[2] += d_
            elif d_ < 0:
                g_[3] += d_
    day = None
    if base is not None:
        day = {
            "since": base["time"],
            "late": base["late"],
            "ce": ce_total - base["ce"],
            "pe": pe_total - base["pe"],
            "ce_pct": ((ce_total - base["ce"]) / base["ce"] * 100) if base["ce"] else None,
            "pe_pct": ((pe_total - base["pe"]) / base["pe"] * 100) if base["pe"] else None,
        }

    if day is not None:
        ce_d, pe_d = [], []
        bsn = base.get("snap") or {}
        for r in parsed:
            sk = str(int(r["strike"])) if float(r["strike"]).is_integer() else str(r["strike"])
            b0 = bsn.get(sk)
            if b0:
                ce_d.append((r["strike"], r["ce_oi"] - b0["ce"]))
                pe_d.append((r["strike"], r["pe_oi"] - b0["pe"]))

        def best(lst, add):
            items = [x for x in lst if (x[1] > 0 if add else x[1] < 0)]
            items.sort(key=(lambda x: -x[1]) if add else (lambda x: x[1]))
            return [{"strike": s, "d": d} for s, d in items[:3]]

        day["gross"] = {
            "ce_add": sum(x[1] for x in ce_d if x[1] > 0), "ce_red": sum(x[1] for x in ce_d if x[1] < 0),
            "pe_add": sum(x[1] for x in pe_d if x[1] > 0), "pe_red": sum(x[1] for x in pe_d if x[1] < 0)}
        if gr["s"]:
            day["gross"] = {"ce_add": sum(v[0] for v in gr["s"].values()), "ce_red": sum(v[1] for v in gr["s"].values()),
                            "pe_add": sum(v[2] for v in gr["s"].values()), "pe_red": sum(v[3] for v in gr["s"].values())}
        day["top"] = {"ce_add": best(ce_d, True), "ce_red": best(ce_d, False),
                      "pe_add": best(pe_d, True), "pe_red": best(pe_d, False)}

    history.append((now, snapshot))
    history[:] = history[-HISTORY_KEEP:]

    atm = min((r["strike"] for r in parsed), key=lambda x: abs(x - spot)) if parsed and spot else None

    def delta(strike, side, seconds):
        if strike is None:
            return None
        strike_key = str(int(strike)) if float(strike).is_integer() else str(strike)
        target = now - seconds
        for ts, old_values in reversed(history[:-1]):
            if ts <= target and strike_key in old_values:
                return snapshot[strike_key][side] - old_values[strike_key][side]
        return None

    def pdelta(strike, side, seconds):
        # option price change over the last `seconds` (None until enough history)
        strike_key = str(int(strike)) if float(strike).is_integer() else str(strike)
        field = "cp" if side == "ce" else "pp"
        now_p = snapshot.get(strike_key, {}).get(field)
        if now_p is None:
            return None
        target = now - seconds
        for ts, old_values in reversed(history[:-1]):
            old_p = old_values.get(strike_key, {}).get(field)
            if ts <= target and old_p is not None:
                return now_p - old_p
        return None

    def gwin(sk, seconds):
        # total OI added / reduced step by step inside the last `seconds`
        target = now - seconds
        i0 = next((i for i, (ts, _v) in enumerate(history) if ts >= target), len(history) - 1)
        if i0 > 0:
            i0 -= 1
        g = [0, 0, 0, 0]
        for i in range(i0, len(history) - 1):
            a_ = history[i][1].get(sk)
            b_ = history[i + 1][1].get(sk)
            if not a_ or not b_:
                continue
            d = b_["ce"] - a_["ce"]
            if d > 0:
                g[0] += d
            elif d < 0:
                g[1] += d
            d = b_["pe"] - a_["pe"]
            if d > 0:
                g[2] += d
            elif d < 0:
                g[3] += d
        return g

    by_strike = sorted(parsed, key=lambda r: r["strike"])
    if atm is not None:
        ai = next((i for i, r in enumerate(by_strike) if r["strike"] == atm), 0)
        selected = by_strike[max(0, ai - 5): ai + 7]   # 5 below ATM, ATM, 6 above (e.g. 25450 to 26000)
    else:
        selected = by_strike[:12]
    rows = []
    for row in selected:
        out = dict(row, is_atm=(row["strike"] == atm))
        sk_ = str(int(row["strike"])) if float(row["strike"]).is_integer() else str(row["strike"])
        out["g"] = {str(m_): gwin(sk_, m_ * 60) for m_ in (2, 5, 15, 30, 60, 120)}
        out["g"]["day"] = list(gr["s"].get(sk_, [0, 0, 0, 0]))
        for minutes in WINDOWS:
            out[f"ce_{minutes}m"] = delta(row["strike"], "ce", minutes * 60)
            out[f"pe_{minutes}m"] = delta(row["strike"], "pe", minutes * 60)
            out[f"ce_p{minutes}m"] = pdelta(row["strike"], "ce", minutes * 60)
            out[f"pe_p{minutes}m"] = pdelta(row["strike"], "pe", minutes * 60)
        # whole-day change per strike (since the 09:15 baseline snapshot)
        sk = str(int(row["strike"])) if float(row["strike"]).is_integer() else str(row["strike"])
        bsnap = base["snap"] if base is not None else None
        if bsnap is not None and sk in bsnap and sk in snapshot:
            out["ce_day"] = snapshot[sk]["ce"] - bsnap[sk]["ce"]
            out["pe_day"] = snapshot[sk]["pe"] - bsnap[sk]["pe"]
            for sd, fld in (("ce", "cp"), ("pe", "pp")):
                a, b = snapshot[sk].get(fld), bsnap[sk].get(fld)
                out[f"{sd}_pday"] = (a - b) if (a is not None and b is not None) else None
        else:
            out["ce_day"] = out["pe_day"] = out["ce_pday"] = out["pe_pday"] = None
        rows.append(out)

    timeframes = {}
    for minutes in WINDOWS:
        ce_change = pe_change = None
        target = now - minutes * 60
        old_snapshot = None
        for ts, old_values in reversed(history[:-1]):
            if ts <= target:
                old_snapshot = old_values
                break
        if old_snapshot is not None:
            ce_change = ce_total - sum(v["ce"] for v in old_snapshot.values())
            pe_change = pe_total - sum(v["pe"] for v in old_snapshot.values())
        timeframes[str(minutes)] = {"ce": ce_change, "pe": pe_change}
    timeframes["day"] = {"ce": day["ce"] if day else None, "pe": day["pe"] if day else None}

    # --- Key levels and chart data ---
    ordered = sorted(parsed, key=lambda r: r["strike"])
    # --- Support / Resistance tags on each displayed strike ---
    window = [r for r in ordered if atm is not None and abs(r["strike"] - atm) <= (chain.get("_range") or LEVEL_RANGE)] or ordered
    max_ce = max((r["ce_oi"] for r in window if atm is None or r["strike"] >= atm), default=0)
    max_pe = max((r["pe_oi"] for r in window if atm is None or r["strike"] <= atm), default=0)

    def grade(value, top):
        if not top:
            return None
        ratio = value / top
        if ratio >= STRONG_RATIO:
            return "Strong"
        if ratio >= MEDIUM_RATIO:
            return "Medium"
        return None

    for row in rows:
        tags = []
        if atm is not None:
            if row["strike"] >= atm:      # Call OI wall at/above ATM = resistance
                g = grade(row["ce_oi"], max_ce)
                if g:
                    tags.append({"side": "R", "grade": g})
            if row["strike"] <= atm:      # Put OI wall at/below ATM = support
                g = grade(row["pe_oi"], max_pe)
                if g:
                    tags.append({"side": "S", "grade": g})
        row["tags"] = tags
    chart = []
    if ordered and atm is not None:
        idx = next((i for i, r in enumerate(ordered) if r["strike"] == atm), 0)
        chart = []
        bsn2 = base["snap"] if base is not None else None
        for r in ordered[max(0, idx - 7): idx + 8]:
            item = {"strike": r["strike"], "ce": r["ce_oi"], "pe": r["pe_oi"],
                    "ce_pd": (r["ce_oi"] - r["ce_poi"]) if r.get("ce_poi") is not None else None,
                    "pe_pd": (r["pe_oi"] - r["pe_poi"]) if r.get("pe_poi") is not None else None}
            for minutes in WINDOWS:
                item[f"ce_{minutes}m"] = delta(r["strike"], "ce", minutes * 60)
                item[f"pe_{minutes}m"] = delta(r["strike"], "pe", minutes * 60)
            k2 = str(int(r["strike"])) if float(r["strike"]).is_integer() else str(r["strike"])
            if bsn2 is not None and k2 in bsn2 and k2 in snapshot:
                item["ce_day"] = snapshot[k2]["ce"] - bsn2[k2]["ce"]
                item["pe_day"] = snapshot[k2]["pe"] - bsn2[k2]["pe"]
            else:
                item["ce_day"] = item["pe_day"] = None
            chart.append(item)

    pcr = round(pe_total / ce_total, 3) if ce_total else None

    # --- PCR change since market open (first snapshot at/after 09:15 IST) ---
    pcr_chg = None
    if pcr is not None:
        pb = st.get("pcr_base")
        if pb is not None and pb["date"] != today:
            pb = st["pcr_base"] = None
        if pb is None and after_open:
            pb = st["pcr_base"] = {"date": today, "time": now_ist.strftime("%H:%M"), "pcr": pcr, "late": late}
        if pb is not None:
            diff = pcr - pb["pcr"]
            pcr_chg = {
                "since": pb["time"],
                "late": pb["late"],
                "base": pb["pcr"],
                "diff": round(diff, 3),
                "pct": (diff / pb["pcr"] * 100) if pb["pcr"] else None,
            }
    if spot:
        c1 = st.setdefault("c1", [])
        tm = int(now // 60) * 60000
        tv_now = sum((r.get("ce_vol") or 0) + (r.get("pe_vol") or 0) for r in ordered)
        ltv = st.get("last_tv")
        dv = (tv_now - ltv) if (ltv is not None and tv_now >= ltv) else 0
        st["last_tv"] = tv_now
        cv_now = sum((r.get("ce_vol") or 0) for r in ordered)
        pv_now = sum((r.get("pe_vol") or 0) for r in ordered)
        lcv, lpv = st.get("last_cv"), st.get("last_pv")
        dcv = (cv_now - lcv) if (lcv is not None and cv_now >= lcv) else 0
        dpv = (pv_now - lpv) if (lpv is not None and pv_now >= lpv) else 0
        st["last_cv"], st["last_pv"] = cv_now, pv_now
        if c1 and c1[-1][0] == tm:
            c1[-1][2] = max(c1[-1][2], spot)
            c1[-1][3] = min(c1[-1][3], spot)
            c1[-1][4] = spot
            while len(c1[-1]) < 8:
                c1[-1].append(0)
            c1[-1][5] += dv
            c1[-1][6] += dcv
            c1[-1][7] += dpv
        else:
            c1.append([tm, spot, spot, spot, spot, dv, dcv, dpv])
            del c1[:-4000]
    spot_chg = None
    if spot:
        sb = st.get("spot_base")
        if sb is not None and sb["date"] != today:
            sb = st["spot_base"] = None
        ls = st.get("last_spot")
        if sb is None and ls and ls["date"] != today:
            sb = st["spot_base"] = {"date": today, "spot": ls["spot"], "prev_close": True}
        if sb is None and after_open:
            sb = st["spot_base"] = {"date": today, "spot": spot}
        st["last_spot"] = {"date": today, "spot": spot}
        if sb is not None:
            sd = spot - sb["spot"]
            spot_chg = {"diff": round(sd, 2), "pct": (sd / sb["spot"] * 100) if sb["spot"] else None}
    if pcr is not None:
        tv = sum((r.get("ce_vol") or 0) + (r.get("pe_vol") or 0) for r in ordered)
        st["pcr"].append([int(now * 1000), pcr, tv])
        st["pcr"][:] = st["pcr"][-TREND_POINTS:]

    return {
        "expiry": chain.get("expiry"),
        "spot": spot,
        "atm": atm,
        "pcr": pcr,
        "ce_total": ce_total,
        "pe_total": pe_total,
        "rows": rows,
        "timeframes": timeframes,
        "day": day,
        "max_pain": max_pain(parsed),
        "chart": chart,
        "pcr_chg": pcr_chg,
        "spot_chg": spot_chg,
        "trend": list(st["pcr"]),
    }


def poll_loop():
    global api
    mint_after = 0.0          # never ask SAHI for a new login token more often than this allows
    while True:
        wait = REFRESH_SECONDS if _market_hours() else 60     # fewer calls when the market is closed
        try:
            if api is None:
                if time.time() < mint_after:
                    time.sleep(min(30, max(1, mint_after - time.time())))
                    continue
                mint_after = time.time() + 600
                api = make_api()

            chains = fetch_chains(api)
            now = time.time()
            data = {}
            order = []
            for chain in chains:
                key = chain_key(chain)
                if key in data:
                    continue
                data[key] = process_chain(chain, key, now)
                order.append(key)
            for stale in [k for k in store if "|" not in k and k not in data]:
                del store[stale]

            first = chains[0]
            raw_sample.clear()
            raw_sample.update(
                keys=list(first.keys()),
                first_strike=(first.get("strikes") or [None])[0],
            )

            with lock:
                payload.update(
                    connected=True,
                    error="",
                    note=extra_state["note"],
                    updated=datetime.now(IST).strftime("%d-%b %Y %H:%M:%S"),
                    updated_ts=time.time(),
                )
                sahi_part["expiries"] = [{"key": k, "raw": data[k]["expiry"]} for k in order]
                sahi_part["data"] = data
                merge_payload()

        except Exception as exc:
            with lock:
                payload.update(connected=False, error=f"{type(exc).__name__}: {exc}")
            wait = REFRESH_SECONDS
            low = f"{type(exc).__name__} {exc}".lower()
            if "mintlimit" in low:
                # SAHI token quota is used up for today: stop asking until it resets (06:00 IST)
                n_ = datetime.now(IST)
                nxt = n_.replace(hour=6, minute=2, second=0, microsecond=0)
                if nxt <= n_:
                    nxt += timedelta(days=1)
                mint_after = time.time() + (nxt - n_).total_seconds()
                api = None
                wait = 30
            elif "429" in low or "ratelimit" in low:
                wait = 60                     # slow down, keep the same login
            elif any(w_ in low for w_ in ("401", "403", "unauthor", "expired", "token", "auth")):
                api = None                    # login problem: log in again (at most once per 10 min)
            # any other error (timeout, network): keep the same login and just try again

        time.sleep(wait)


IST_MS = 19800000


def build_candles(m):
    """Aggregate stored 1-minute spot candles into m-minute candles, plus VWAP and MACD(12,26,9)."""
    c1 = []
    for k, st in list(store.items()):
        if "|" not in k and st.get("c1"):
            c1 = list(st["c1"])
            break
    out = []
    for r in c1:
        t = r[0]
        vol = r[5] if len(r) > 5 else 0
        cvol = r[6] if len(r) > 7 else 0
        pvol = r[7] if len(r) > 7 else 0
        day0 = (t + IST_MS) // 86400000 * 86400000 - IST_MS
        mm_ = (t - day0) // 60000
        if mm_ < 555 or mm_ > 930:          # only the 09:15-15:30 session (no pre-open noise)
            continue
        if m >= 1440:
            b = day0
        elif m in (60, 120):
            mins = (t - day0) // 60000
            b = day0 + (555 + max(0, (mins - 555)) // m * m) * 60000
        else:
            b = t // (m * 60000) * (m * 60000)
        if out and out[-1][0] == b:
            o = out[-1]
            o[2] = max(o[2], r[2]); o[3] = min(o[3], r[3]); o[4] = r[4]; o[5] += vol; o[6] += cvol; o[7] += pvol
        else:
            out.append([b, r[1], r[2], r[3], r[4], vol, cvol, pvol])
    vwap = []
    cur_day, pv, vv, ps, pn = None, 0.0, 0.0, 0.0, 0
    for c in out:
        day = (c[0] + IST_MS) // 86400000
        if day != cur_day:
            cur_day, pv, vv, ps, pn = day, 0.0, 0.0, 0.0, 0
        typ = (c[2] + c[3] + c[4]) / 3.0
        pv += typ * c[5]; vv += c[5]; ps += typ; pn += 1
        vwap.append(None if m >= 1440 else round(pv / vv if vv > 0 else ps / pn, 2))
    closes = [c[4] for c in out]

    def ema(vals, n, start):
        res = [None] * len(vals)
        k_ = 2.0 / (n + 1)
        e = None
        for i in range(start, len(vals)):
            if vals[i] is None:
                continue
            e = vals[i] if e is None else vals[i] * k_ + e * (1 - k_)
            res[i] = e
        return res
    e12, e26 = ema(closes, 12, 0), ema(closes, 26, 0)
    # like TradingView: start from the first candle (early values settle after about 34 candles)
    macd = [(e12[i] - e26[i]) if i >= 1 else None for i in range(len(closes))]
    sig = ema(macd, 9, 1)
    hist = [(macd[i] - sig[i]) if (macd[i] is not None and sig[i] is not None) else None for i in range(len(closes))]
    n = 60
    rd = lambda a: [None if x is None else round(x, 2) for x in a[-n:]]
    dh = dl = None
    if out:
        d0_ = (out[-1][0] + IST_MS) // 86400000 * 86400000 - IST_MS
        td_ = [c for c in out if c[0] >= d0_]
        dh, dl = max(c[2] for c in td_), min(c[3] for c in td_)
    return {"c": [[c[0], c[1], c[2], c[3], c[4]] for c in out[-n:]], "v": [[c[6], c[7]] for c in out[-n:]], "lot": LOT_SIZE, "dh": dh, "dl": dl, "vwap": vwap[-n:],
            "macd": rd(macd), "sig": rd(sig), "hist": rd(hist), "n": len(out)}


class Handler(BaseHTTPRequestHandler):
    def authorized(self):
        if not DASH_PASSWORD:
            return True
        header = self.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                decoded = base64.b64decode(header[6:]).decode("utf-8", "ignore")
                password = decoded.split(":", 1)[1] if ":" in decoded else ""
                return hmac.compare_digest(password.encode(), DASH_PASSWORD.encode())
            except Exception:
                return False
        return False

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/data", "/raw", "/rawdhan", "/methods", "/spot", "/rawltp", "/heat", "/rawheat", "/minbt", "/emabt", "/emadbg", "/backtest", "/backtest.json", "/candles", "/ai", "/signal", "/testpush") and not self.authorized():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="NIFTY OI"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path == "/":
            body = PAGE.encode()
            content_type = "text/html; charset=utf-8"
        elif path == "/data":
            with lock:
                body = json.dumps(payload).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/raw":
            body = json.dumps(raw_sample, default=str, indent=2).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/spot":
            body = json.dumps({k: spot_live[k] for k in ("spot", "diff", "pct", "ts", "err")}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/candles":
            try:
                q_ = dict(x.split("=", 1) for x in urlparse(self.path).query.split("&") if "=" in x)
                m_ = int(q_.get("m", "5"))
                if m_ not in (1, 5, 15, 60, 120, 1440):
                    m_ = 5
                body = json.dumps(build_candles(m_)).encode()
            except Exception as exc:
                body = json.dumps({"c": [], "err": str(exc)}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/signal":
            body = json.dumps({k: sig_live[k] for k in ("name", "label", "score", "why", "spot", "ts", "sent", "err")}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/testpush":
            body = json.dumps({"result": push_notify("NIFTY test", "Test push from your NIFTY dashboard. If you see this, alerts work.")}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/ai":
            body = json.dumps(ai_analyse()).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/heat":
            body = json.dumps({"rows": heat_live["rows"], "ts": heat_live["ts"], "err": heat_live["err"], "missing": heat_live["missing"], "dn": heat_live["dn"], "dtot": len(heat_live["ids"]), "dday": heat_live["dday"], "n50": NIFTY50, "h2n": heat_live.get("h2n", 0), "h2err": heat_live.get("h2err", ""), "brk0": heat_live.get("brk0", 150), "w200n": heat_live.get("w200n", 0), "m1n": heat_live.get("m1n", 0), "m1err": heat_live.get("m1err", "")}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/minbt":
            from urllib.parse import parse_qs
            q = parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
            try:
                tf_ = int((q.get("tf") or ["1"])[0])
                rl_ = int((q.get("rule") or ["0"])[0])
                body = json.dumps(minbt_json(tf_ if tf_ in (1, 5, 15, 30) else 1, 0 if rl_ == 0 else 1)).encode()
            except Exception as exc:
                body = json.dumps({"err": str(exc)[:120]}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/emabt":
            try:
                body = json.dumps(emabt_json()).encode()
            except Exception as exc:
                body = json.dumps({"err": str(exc)[:120]}).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/backtest.json":
            body = json.dumps(backtest_json()).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/backtest":
            body = backtest_html().encode()
            content_type = "text/html; charset=utf-8"
        elif path == "/emadbg":
            from urllib.parse import parse_qs
            sym = (parse_qs(urlparse(self.path).query).get("s") or ["INDHOTEL"])[0].upper()
            cl = (heat_live.get("daily") or {}).get(sym) or []
            dbg = (heat_live.get("ddbg") or {}).get(sym) or {}
            ltp = None
            for rr in heat_live.get("rows") or []:
                if rr[0] == sym:
                    ltp = rr[1]
            out = {"sym": sym, "ltp": ltp}
            if cl and ltp is not None:
                seq = list(cl) + [ltp]
                dts = list((heat_live.get("ddates") or {}).get(sym) or [])
                e1, e2 = _ema_series(seq, EMA_FAST), _ema_series(seq, EMA_SLOW)
                n = min(8, len(seq))
                rows_ = []
                for k in range(-n, 0):
                    dt = dts[k + 1] if (len(dts) == len(cl) and k + 1 < 0) else "LIVE"
                    rows_.append({"date": dt, "close": round(seq[k], 2), "ema9": round(e1[k], 2) if e1[k] is not None else None, "ema21": round(e2[k], 2) if e2[k] is not None else None})
                out["last_bars"] = rows_
                out["bars_total"] = len(seq)
                out["emx_last"] = _emx_last(seq)
            else:
                out["note"] = "no daily data for this symbol yet"
            body = json.dumps(out, indent=1).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/rawheat":
            body = json.dumps(heat_live, default=str, indent=2).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/rawltp":
            body = json.dumps(spot_live, default=str, indent=2).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/methods":
            info = {}
            try:
                a_ = api
                info["type"] = type(a_).__name__
                info["methods"] = {}
                for n in dir(a_):
                    if n.startswith("_"):
                        continue
                    try:
                        o = getattr(a_, n)
                        if callable(o):
                            try:
                                info["methods"][n] = str(inspect.signature(o))
                            except Exception:
                                info["methods"][n] = "?"
                    except Exception:
                        pass
            except Exception as exc:
                info["error"] = str(exc)
            body = json.dumps(info, default=str, indent=2).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/rawdhan":
            body = json.dumps(dhan_raw, default=str, indent=2).encode()
            content_type = "application/json; charset=utf-8"
        elif path == "/manifest.json":
            body = MANIFEST
            content_type = "application/manifest+json"
        elif path == "/icon-192.png":
            body = ICON_192
            content_type = "image/png"
        elif path == "/icon-512.png":
            body = ICON_512
            content_type = "image/png"
        elif path == "/sw.js":
            body = SERVICE_WORKER
            content_type = "application/javascript"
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


def dhan_post(path, body):
    import urllib.request
    req = urllib.request.Request(
        "https://api.dhan.co/v2" + path,
        data=json.dumps(body).encode(),
        headers={"access-token": DHAN_TOKEN, "client-id": DHAN_CLIENT_ID,
                 "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


def _paise(v):
    n = num_or_none(v)
    return None if n is None else n * 100


def dhan_leg(leg):
    if not isinstance(leg, dict):
        return None
    iv = num_or_none(leg.get("implied_volatility"))
    return {
        "open_interest": leg.get("oi", leg.get("open_interest")) or 0,
        "last_trade_price": _paise(leg.get("last_price")),
        "volume_today": leg.get("volume"),
        "prev_close_price": _paise(leg.get("previous_close_price")),
        "prev_open_interest": leg.get("previous_oi"),
        "top_bid_qty": leg.get("top_bid_quantity"),
        "top_ask_qty": leg.get("top_ask_quantity"),
        "implied_volatility": iv if iv else None,
    }


def dhan_to_chain(resp, expiry, rng):
    d = resp.get("data") or {}
    strikes = []
    for k, v in (d.get("oc") or {}).items():
        try:
            strike = float(k)
        except (TypeError, ValueError):
            continue
        strikes.append({"strike": strike * 100, "ce": dhan_leg((v or {}).get("ce")), "pe": dhan_leg((v or {}).get("pe"))})
    return {"last_price": (num_or_none(d.get("last_price")) or 0) * 100, "expiry": expiry,
            "strikes": strikes, "_range": rng}


def dhan_loop():
    exp_cache = {}
    while True:
        if not (DHAN_CLIENT_ID and DHAN_TOKEN):
            return
        try:
            exps_out, data = [], {}
            notes = []
            for name, sid, rng in DHAN_INDICES:
                try:
                    cached = exp_cache.get(name)
                    if not cached or time.time() - cached[0] > 600:
                        lst = dhan_post("/optionchain/expirylist", {"UnderlyingScrip": sid, "UnderlyingSeg": "IDX_I"})
                        exp_cache[name] = cached = (time.time(), list(lst.get("data") or []))
                        time.sleep(3.1)
                    for e in cached[1][:DHAN_EXPIRIES]:
                        resp = dhan_post("/optionchain", {"UnderlyingScrip": sid, "UnderlyingSeg": "IDX_I", "Expiry": e})
                        time.sleep(3.1)
                        chain = dhan_to_chain(resp, e, rng)
                        if not chain["strikes"]:
                            notes.append(f"{name} {e}: no data ({str(resp)[:80]})")
                            continue
                        key = f"{name}|{e}"
                        data[key] = process_chain(chain, key, time.time())
                        exps_out.append({"key": key, "raw": e, "idx": name})
                        dhan_raw[name] = {"expiry": e, "first_strike": chain["strikes"][0]}
                except Exception as exc:
                    notes.append(f"{name}: {type(exc).__name__}: {str(exc)[:100]}")
                    exp_cache.pop(name, None)
            with lock:
                dhan_part["expiries"] = exps_out
                dhan_part["data"] = data
                dhan_part["note"] = " | ".join(notes)
                merge_payload()
        except Exception as exc:
            with lock:
                dhan_part["note"] = f"Dhan: {type(exc).__name__}: {str(exc)[:100]}"
                merge_payload()
        time.sleep(REFRESH_SECONDS)


def keep_alive():
    """Ping our own public URL every 10 min so the free Render instance does not sleep."""
    import urllib.request
    url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if not url:
        return
    while True:
        time.sleep(600)
        try:
            urllib.request.urlopen(url + "/health", timeout=20).read()
        except Exception:
            pass


FAST_SPOT_SECONDS = float(os.environ.get("FAST_SPOT_SECONDS", "1.5"))
FAST_ALWAYS = os.environ.get("FAST_SPOT_ALWAYS", "").strip() == "1"
spot_live = {"spot": None, "diff": None, "pct": None, "ts": 0, "err": "", "raw": None}


def _find_num(o):
    keys = ("last_trade_price", "ltp", "last_price", "lastPrice", "price")
    if isinstance(o, dict):
        for k in keys:
            v = o.get(k)
            try:
                if v is not None and not isinstance(v, bool):
                    return float(v)
            except (TypeError, ValueError):
                pass
        for v in o.values():
            r = _find_num(v)
            if r is not None:
                return r
    elif isinstance(o, (list, tuple)):
        for v in o:
            r = _find_num(v)
            if r is not None:
                return r
    return None


def _market_hours():
    n = datetime.now(IST)
    m = n.hour * 60 + n.minute
    return n.weekday() < 5 and 9 * 60 <= m <= 15 * 60 + 35


def _chain_spot_and_base():
    cs = base = None
    try:
        for cd in (sahi_part.get("data") or {}).values():
            if cd.get("spot"):
                cs = cd["spot"]
                break
        for k, st in list(store.items()):
            if "|" not in k and st.get("spot_base"):
                base = st["spot_base"]["spot"]
                break
    except Exception:
        pass
    return cs, base


# ---------------- Signal (same rules as the screen) + phone push alerts ----------------
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()           # free push via the ntfy app
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()     # optional: Telegram bot
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
LOT_SIZE = max(1, int(os.environ.get("LOT_SIZE", "65")))          # Nifty lot size, used to show volume in lots
SIGNAL_GAP = int(os.environ.get("SIGNAL_GAP", "180"))           # at least this many seconds between pushes
SIGNAL_NOTIFY_WAIT = os.environ.get("SIGNAL_NOTIFY_WAIT", "").strip() == "1"
sig_live = {"name": None, "label": None, "score": None, "why": [], "spot": None, "ts": 0, "sent": None, "sent_ts": 0, "err": ""}


def compute_signal():
    cd = next(iter((sahi_part.get("data") or {}).values()), None)
    if not cd:
        return None
    day, sc = cd.get("day"), cd.get("spot_chg")
    if not day or day.get("ce") is None or sc is None:
        return None
    t, why = 0, []
    pcr = cd.get("pcr")
    if pcr is not None:
        if pcr >= 1.1:
            t += 1; why.append("PCR high")
        elif pcr <= 0.8:
            t -= 1; why.append("PCR low")
    dp, dc = day.get("pe") or 0, day.get("ce") or 0
    if dp > 0 and dp > dc * 1.2:
        t += 1; why.append("Put OI adding more")
    elif dc > 0 and dc > dp * 1.2:
        t -= 1; why.append("Call OI adding more")
    elif dc < 0 and dp >= 0:
        t += 1; why.append("Call OI reducing")
    elif dp < 0 and dc >= 0:
        t -= 1; why.append("Put OI reducing")
    pc = sc.get("pct")
    if pc is not None:
        if pc >= 0.15:
            t += 1; why.append("Spot up")
        elif pc <= -0.15:
            t -= 1; why.append("Spot down")
    tf = (cd.get("timeframes") or {}).get("15")
    if tf and tf.get("ce") is not None:
        d = (tf.get("pe") or 0) - (tf.get("ce") or 0)
        if d > 0 and abs(d) > abs(tf.get("ce") or 0) * 0.2:
            t += 1; why.append("15m: Put side stronger")
        elif d < 0 and abs(d) > abs(tf.get("pe") or 0) * 0.2:
            t -= 1; why.append("15m: Call side stronger")
    try:
        c5 = build_candles(5)
        if c5["c"]:
            lc, v = c5["c"][-1], c5["vwap"][-1]
            if v is not None:
                if lc[4] > v:
                    t += 1; why.append("Spot above VWAP")
                elif lc[4] < v:
                    t -= 1; why.append("Spot below VWAP")
            h = c5["hist"][-1]
            if h is not None:
                if h > 0:
                    t += 1; why.append("MACD histogram positive")
                elif h < 0:
                    t -= 1; why.append("MACD histogram negative")
    except Exception:
        pass
    if t >= 4:
        label, name = "SB", "STRONG BUY side (CALL)"
    elif t >= 2:
        label, name = "B", "BUY side (CALL)"
    elif t <= -4:
        label, name = "SS", "STRONG SELL side (PUT)"
    elif t <= -2:
        label, name = "S", "SELL side (PUT)"
    else:
        label, name = "W", "WAIT"
    return {"label": label, "name": name, "score": t, "why": why, "spot": cd.get("spot")}


def push_notify(title, msg):
    """Send a push to the phone. Returns text about what happened."""
    import urllib.request
    done = []
    if NTFY_TOPIC:
        try:
            req = urllib.request.Request("https://ntfy.sh/" + NTFY_TOPIC, data=msg.encode("utf-8"),
                                         headers={"Title": title.encode("ascii", "ignore").decode() or "NIFTY", "Priority": "high", "Tags": "chart_with_upwards_trend", "User-Agent": "Mozilla/5.0 nifty-dashboard"})
            urllib.request.urlopen(req, timeout=15).read()
            done.append("ntfy ok")
        except Exception as exc:
            det = ""
            try:
                det = f" {exc.code} {exc.read().decode('utf-8','ignore')[:120]}"
            except Exception:
                det = " " + str(exc)[:120]
            done.append(f"ntfy failed: {type(exc).__name__}{det}")
    if TG_TOKEN and TG_CHAT:
        try:
            body = json.dumps({"chat_id": TG_CHAT, "text": title + "\n" + msg}).encode()
            req = urllib.request.Request(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=body,
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=15).read()
            done.append("telegram ok")
        except Exception as exc:
            done.append(f"telegram failed: {type(exc).__name__}")
    return ", ".join(done) if done else "no channel set (add NTFY_TOPIC or TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID)"


def signal_loop():
    stable_label, stable_n = None, 0
    while True:
        try:
            r = compute_signal()
            if r:
                sig_live.update(name=r["name"], label=r["label"], score=r["score"], why=r["why"], spot=r["spot"], ts=time.time(), err="")
                if r["label"] == stable_label:
                    stable_n += 1
                else:
                    stable_label, stable_n = r["label"], 1
                want = r["label"] != sig_live["sent"] and (r["label"] != "W" or SIGNAL_NOTIFY_WAIT)
                if (stable_n >= 3 and want and _market_hours() and (r["label"] in ("SB", "SS") or time.time() - sig_live["sent_ts"] >= SIGNAL_GAP)):
                    sp = f"{r['spot']:,.1f}" if r.get("spot") else "-"
                    msg = f"{r['name']}  (score {r['score']:+d})\nNIFTY {sp}\n" + " | ".join(r["why"])
                    res = push_notify("NIFTY " + r["name"].split(" side")[0], msg)
                    sig_live.update(sent=r["label"], sent_ts=time.time(), err=res)
        except Exception as exc:
            sig_live["err"] = f"{type(exc).__name__}: {exc}"[:200]
        time.sleep(10)


# ---------------- AI analysis (button only; needs ANTHROPIC_API_KEY) ----------------
AI_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.environ.get("AI_MODEL", "claude-sonnet-5-5").strip()
AI_MAX_DAY = int(os.environ.get("AI_MAX_DAY", "40"))
ai_state = {"day": "", "n": 0, "last": 0.0, "text": ""}
AI_SYSTEM = (
    "You are a careful NIFTY option-chain analyst. Reply in simple Bengali (Bangla script, keep English "
    "market terms like PCR, OI, VWAP, MACD). Use at most 9 short lines. Line 1: the signal, one of "
    "'Buy side (CALL)', 'Sell side (PUT)' or 'Wait', with strength (weak / medium / strong). Then 3-5 short "
    "reasons using ONLY the numbers given. Then one line on what could make this wrong, and one line with the "
    "nearest resistance and support if given. Never promise profit. Last line: 'এটা পরামর্শ নয়, সিদ্ধান্ত আপনার।'"
)


def ai_summary():
    cd = next(iter((sahi_part.get("data") or {}).values()), None)
    if not cd:
        return None
    rows = cd.get("rows") or []
    atm = cd.get("atm")
    near = []
    for r in rows:
        if atm is not None and abs(r["strike"] - atm) <= 150:
            g = r.get("g") or {}
            near.append({"strike": r["strike"], "ce_oi": r.get("ce_oi"), "pe_oi": r.get("pe_oi"),
                         "g15": g.get("15"), "g_day": g.get("day")})
    day = cd.get("day") or {}
    out = {"spot": cd.get("spot"), "atm": atm, "pcr": cd.get("pcr"), "spot_change": cd.get("spot_chg"),
           "total_call_oi": cd.get("ce_total"), "total_put_oi": cd.get("pe_total"),
           "day_call_oi_change": day.get("ce"), "day_put_oi_change": day.get("pe"), "day_gross": day.get("gross"),
           "max_pain": cd.get("max_pain"), "near_strikes (g=[ce_up,ce_down,pe_up,pe_down])": near}
    try:
        c5 = build_candles(5)
        out["candles_5m_last6_[t,o,h,l,c]"] = c5["c"][-6:]
        out["vwap_last"] = c5["vwap"][-1] if c5["vwap"] else None
        out["macd_hist_last3"] = c5["hist"][-3:]
    except Exception:
        pass
    return out


def ai_analyse():
    if not AI_KEY:
        return {"err": "AI key is not set. Add ANTHROPIC_API_KEY in Render > Environment."}
    today = datetime.now(IST).strftime("%Y-%m-%d")
    if ai_state["day"] != today:
        ai_state.update(day=today, n=0)
    if time.time() - ai_state["last"] < 20 and ai_state["text"]:
        return {"text": ai_state["text"], "cached": True}
    if ai_state["n"] >= AI_MAX_DAY:
        return {"err": f"Daily AI limit reached ({AI_MAX_DAY}). Change AI_MAX_DAY in Render if you want more."}
    summ = ai_summary()
    if not summ:
        return {"err": "No market data yet. Try after the data loads."}
    import urllib.request
    import urllib.error
    body = {"model": AI_MODEL, "max_tokens": 700, "system": AI_SYSTEM,
            "messages": [{"role": "user", "content": "Current data (JSON):\n" + json.dumps(summ, default=str)}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                 headers={"x-api-key": AI_KEY, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    try:
        resp = json.loads(urllib.request.urlopen(req, timeout=50).read().decode("utf-8", "replace"))
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text").strip()
        if not text:
            return {"err": "AI returned no text."}
        ai_state.update(n=ai_state["n"] + 1, last=time.time(), text=text)
        return {"text": text}
    except urllib.error.HTTPError as exc:
        try:
            msg = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            msg = ""
        return {"err": f"AI error {exc.code}: {msg}"}
    except Exception as exc:
        return {"err": f"{type(exc).__name__}: {exc}"[:300]}


def _num(v):
    try:
        if isinstance(v, bool):
            return None
        if isinstance(v, str):
            v = v.replace(",", "").replace("%", "").strip()
        return float(v)
    except Exception:
        return None


def fast_spot_loop():
    while True:
        t0 = time.time()
        try:
            if not (FAST_ALWAYS or _market_hours()) or api is None:
                time.sleep(3)
                continue
            r = api.get_ltp(UNDERLYING_ID)
            spot_live["raw"] = r
            v = _find_num(r)
            if v:
                cs, base = _chain_spot_and_base()
                if cs and abs(v / 100 - cs) < abs(v - cs):
                    v = v / 100
                elif not cs and v > 200000:
                    v = v / 100
                spot_live["spot"] = round(v, 2)
                spot_live["ts"] = time.time()
                spot_live["err"] = ""
                if base:
                    d = v - base
                    spot_live["diff"] = round(d, 2)
                    spot_live["pct"] = d / base * 100
                tm = int(time.time() // 60) * 60000
                for k, st in list(store.items()):
                    if "|" in k:
                        continue
                    c1 = st.get("c1")
                    if c1 and c1[-1][0] == tm:
                        c1[-1][2] = max(c1[-1][2], v)
                        c1[-1][3] = min(c1[-1][3], v)
                        c1[-1][4] = v
        except Exception as exc:
            spot_live["err"] = f"{type(exc).__name__}: {exc}"
            low_ = spot_live["err"].lower()
            time.sleep(30 if ("429" in low_ or "ratelimit" in low_) else 3)
        time.sleep(max(0.3, FAST_SPOT_SECONDS - (time.time() - t0)))


# ---------------- Nifty 50 heatmap (one get_quotes call for all stocks) ----------------
HEAT_SECONDS = float(os.environ.get("HEAT_SECONDS", "5"))
NIFTY50_DEFAULT = ("ADANIENT,ADANIPORTS,APOLLOHOSP,ASIANPAINT,AXISBANK,BAJAJ-AUTO,BAJFINANCE,BAJAJFINSV,BEL,BHARTIARTL,"
                   "CIPLA,COALINDIA,DRREDDY,EICHERMOT,ETERNAL,GRASIM,HCLTECH,HDFCBANK,HDFCLIFE,HINDALCO,"
                   "HINDUNILVR,ICICIBANK,INDIGO,INFY,ITC,JIOFIN,JSWSTEEL,KOTAKBANK,LT,M&M,"
                   "MARUTI,MAXHEALTH,NESTLEIND,NTPC,ONGC,POWERGRID,RELIANCE,SBILIFE,SHRIRAMFIN,SBIN,"
                   "SUNPHARMA,TCS,TATACONSUM,TMPV,TATASTEEL,TECHM,TITAN,TRENT,ULTRACEMCO,BSE")
NIFTY50 = [x.strip() for x in os.environ.get("NIFTY50_SYMBOLS", NIFTY50_DEFAULT).split(",") if x.strip()]
FNO_DEFAULT = "WIPRO,ABB,ABCAPITAL,ALKEM,AMBUJACEM,ANGELONE,APLAPOLLO,AUBANK,AUROPHARMA,BANDHANBNK,BANKBARODA,BANKINDIA,BDL,BHEL,BIOCON,BLUESTARCO,BOSCHLTD,BPCL,BRITANNIA,BSE,CAMS,CANBK,CDSL,CGPOWER,CHOLAFIN,COFORGE,COLPAL,CONCOR,CROMPTON,CUMMINSIND,DABUR,DALBHARAT,DELHIVERY,DIVISLAB,DIXON,DLF,DMART,FEDERALBNK,FORTIS,GAIL,GLENMARK,GMRAIRPORT,GODREJCP,GODREJPROP,HAVELLS,HAL,HDFCAMC,HFCL,HINDPETRO,HINDZINC,HUDCO,ICICIGI,ICICIPRULI,IDEA,IDFCFIRSTB,IEX,IGL,IIFL,INDHOTEL,INDUSTOWER,INOXWIND,IOC,IRCTC,IREDA,IRFC,JINDALSTEL,JSWENERGY,JUBLFOOD,KALYANKJIL,KEI,KFINTECH,KPITTECH,LAURUSLABS,LICHSGFIN,LICI,LODHA,LTF,LUPIN,MANAPPURAM,MANKIND,MARICO,MAZDOCK,MCX,MFSL,MOTHERSON,MPHASIS,MUTHOOTFIN,NATIONALUM,NAUKRI,NBCC,NCC,NHPC,NMDC,NYKAA,OBEROIRLTY,OFSS,OIL,PAGEIND,PATANJALI,PAYTM,PERSISTENT,PETRONET,PFC,PGEL,PHOENIXLTD,PIDILITIND,PIIND,PNB,PNBHOUSING,POLICYBZR,POLYCAB,POWERINDIA,PPLPHARMA,PRESTIGE,RBLBANK,RECLTD,RVNL,SAIL,SBICARD,SHREECEM,SIEMENS,SOLARINDS,SONACOMS,SRF,SUPREMEIND,SUZLON,SWIGGY,SYNGENE,TATACHEM,TATAELXSI,TATAPOWER,TATATECH,TIINDIA,TITAGARH,TORNTPHARM,TORNTPOWER,TVSMOTOR,UNIONBANK,UNITDSPR,UNOMINDA,UPL,VBL,VEDL,VOLTAS,YESBANK,ZYDUSLIFE,AMBER,ASHOKLEY,ASTRAL,BAJAJHLDNG,BALKRISIND,BHARATFORG,BHARTIHEXA,CESC,COCHINSHIP,EXIDEIND,FORCEMOT,GODFRYPHLP,JSWINFRA,KAYNES,MOTILALOFS,NUVAMA,OLAELEC,PREMIERENE,SAMMAANCAP,TMCV,360ONE,ADANIENSOL,ADANIGREEN,ADANIPOWER,ATGL,AWL,ABFRL,ACC,APOLLOTYRE,CHAMBLFERT,COROMANDEL,DEEPAKNTR,ESCORTS,GRANULES,GNFC,HEROMOTOCO,IPCALAB,JKCEMENT,LALPATHLAB,LTTS,LTIM,MRF,NAVINFLUOR,PEL,SJVN,SUNTV,TATACOMM,TRIDENT,ZEEL"
_fno = [x.strip() for x in os.environ.get("FNO_SYMBOLS", FNO_DEFAULT).split(",") if x.strip()]
UNIVERSE = list(NIFTY50)
for _x in _fno:
    if _x not in UNIVERSE:
        UNIVERSE.append(_x)
heat_live = {"rows": [], "ts": 0, "err": "", "missing": [], "raw": None, "ids": {}, "daily": {}, "dn": 0, "dday": ""}


def _qnum(q, *pats):
    """First numeric field of dict q whose lower-case name contains all words of one pattern."""
    if not isinstance(q, dict):
        return None
    for pat in pats:
        words = pat.split("+")
        for k, v in q.items():
            kl = str(k).lower()
            if any(x in kl for x in ("52", "week", "avg", "average", "time", "dpr", "upper", "lower", "qty", "quantity", "depth")):
                continue
            if all(w in kl for w in words) and isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
    return None


def _heat_row(sym, q):
    ltp = _qnum(q, "last_trade_price", "ltp", "last_price")
    prev = _qnum(q, "prev+close", "previous+close", "prev_close", "close_price", "close")
    hi = _qnum(q, "day_high", "high_price", "high")
    lo = _qnum(q, "day_low", "low_price", "low")
    vol = _qnum(q, "volume", "vol")
    if not ltp:
        return None
    pct = chg = None
    if prev:
        chg = (ltp - prev) / 100.0
        pct = (ltp - prev) / prev * 100.0
    return [sym, round(ltp / 100.0, 2), None if chg is None else round(chg, 2),
            None if pct is None else round(pct, 2),
            None if hi is None else round(hi / 100.0, 2), None if lo is None else round(lo / 100.0, 2),
            None if vol is None else int(vol), None if not prev else round(prev / 100.0, 2)]


def _pivot_prev(dates, his, los, cls, kind, today_s):
    """Traditional pivot (H+L+C)/3 of the previous calendar month ('M') or previous ISO week ('W')."""
    try:
        if not dates or not (len(dates) == len(his) == len(los) == len(cls)):
            return None
        t = datetime.strptime(today_s, "%Y-%m-%d")
        if kind == "M":
            cur = t.strftime("%Y-%m")
            key = lambda d: d[:7]
        else:
            cur = "%d-%02d" % t.isocalendar()[:2]
            key = lambda d: "%d-%02d" % datetime.strptime(d, "%Y-%m-%d").isocalendar()[:2]
        groups = {}
        order = []
        for i, d in enumerate(dates):
            k = key(d)
            if k >= cur:
                continue
            if k not in groups:
                groups[k] = []
                order.append(k)
            groups[k].append(i)
        if not order:
            return None
        idx = groups[max(order)]
        h = max(his[i] for i in idx)
        l = min(los[i] for i in idx)
        c = cls[idx[-1]]
        return round((h + l + c) / 3.0, 2)
    except Exception:
        return None


def backtest_stats():
    """Past EMA 9/21 candle-crossing signals on the loaded daily candles: win rate after 1/3/5 days."""
    daily = heat_live.get("daily") or {}
    dopen = heat_live.get("dopen") or {}
    HZ = (1, 3, 5)
    keys = ("all", "rsi", "trend", "emx")
    agg = {side: {k: {h: [] for h in HZ} for k in keys} for side in ("B", "S")}
    base = {h: [] for h in HZ}
    ps = {}
    nsym = 0
    for sym, cl in daily.items():
        op = dopen.get(sym) or []
        n = len(cl)
        if n < 60 or len(op) != n:
            continue
        nsym += 1
        e13, e21, e200 = _ema_series(cl, EMA_FAST), _ema_series(cl, EMA_SLOW), _ema_series(cl, 200)
        for h in HZ:
            for i in range(25, n - h):
                base[h].append(cl[i + h] / cl[i] - 1.0)
        for i in range(25, n - 1):
            a, b = e13[i], e21[i]
            if a is None or b is None:
                continue
            side = None
            if op[i] < min(a, b) and cl[i] > max(a, b):
                side = "B"
            elif op[i] > max(a, b) and cl[i] < min(a, b):
                side = "S"
            if not side:
                continue
            rsi = _rsi_macd(cl[:i + 1])[0]
            sgn = 1.0 if side == "B" else -1.0
            emx_ok = False
            try:
                a0, b0 = e13[i - 1], e21[i - 1]
                gp = abs(cl[i]) * 0.0005
                if a0 is not None and b0 is not None:
                    if side == "B" and a0 <= b0 + 1e-9 and a - b > gp and (b0 - a0) >= (a - b) * 0.999:
                        emx_ok = True
                    if side == "S" and a0 >= b0 - 1e-9 and b - a > gp and (a0 - b0) >= (b - a) * 0.999:
                        emx_ok = True
            except Exception:
                emx_ok = False
            for h in HZ:
                if i + h >= n:
                    continue
                ret = (cl[i + h] / cl[i] - 1.0) * sgn * 100.0
                agg[side]["all"][h].append(ret)
                if emx_ok:
                    agg[side]["emx"][h].append(ret)
                if h == 3:
                    e_ = ps.setdefault(sym, {}).setdefault(side, [0, 0])
                    e_[0] += 1
                    if ret > 0:
                        e_[1] += 1
                if rsi is not None and ((side == "B" and rsi >= 51) or (side == "S" and rsi <= 49)):
                    agg[side]["rsi"][h].append(ret)
                t200 = e200[i] if i < len(e200) else None
                if t200 is not None and ((side == "B" and cl[i] > t200) or (side == "S" and cl[i] < t200)):
                    agg[side]["trend"][h].append(ret)
    return {"n": nsym, "agg": agg, "base": base, "hz": HZ, "ps": ps}


def _bt_events(op, cl, kind):
    """Bar indexes where a signal appears: list of (i, 'B'|'S'). kinds: c2 (candle beyond EMA 9/21), c3 (beyond 9/21/50), c200 (beyond EMA 200), g (EMA50 crosses EMA200)."""
    out = []
    n = len(cl)
    if n < 60 or len(op) != n:
        return out
    e9, e21 = _ema_series(cl, EMA_FAST), _ema_series(cl, EMA_SLOW)
    if kind == "c3":
        e50 = _ema_series(cl, 50)
    elif kind in ("c200", "g"):
        e50 = _ema_series(cl, 50)
        e200 = _ema_series(cl, 200)
    for i in range(55, n):
        if kind in ("c2", "c3"):
            ls = [e9[i], e21[i]] + ([e50[i]] if kind == "c3" else [])
            if None in ls:
                continue
            if op[i] < min(ls) and cl[i] > max(ls):
                out.append((i, "B"))
            elif op[i] > max(ls) and cl[i] < min(ls):
                out.append((i, "S"))
        elif kind == "c200":
            v = e200[i]
            if v is None:
                continue
            if op[i] < v < cl[i]:
                out.append((i, "B"))
            elif op[i] > v > cl[i]:
                out.append((i, "S"))
        elif kind == "g":
            a0, b0, a1, b1 = e50[i - 1], e200[i - 1], e50[i], e200[i]
            if None in (a0, b0, a1, b1):
                continue
            if a0 <= b0 and a1 > b1:
                out.append((i, "B"))
            elif a0 >= b0 and a1 < b1:
                out.append((i, "S"))
    return out


def _bt_run(series, kinds, H):
    """series: {sym: (opens, closes)}. Win = close H bars later is beyond the signal close in the signal direction."""
    ps = {}
    agg = {k: {"B": [0, 0], "S": [0, 0]} for k in kinds}
    up = [0, 0]
    nsym = 0
    for sym, (op, cl) in series.items():
        n = len(cl)
        if n < 60 or len(op) != n:
            continue
        nsym += 1
        for i in range(55, n - H, 3):
            up[0] += 1
            if cl[i + H] > cl[i]:
                up[1] += 1
        for k in kinds:
            for i, side in _bt_events(op, cl, k):
                if i + H >= n:
                    continue
                win = (cl[i + H] > cl[i]) if side == "B" else (cl[i + H] < cl[i])
                e_ = ps.setdefault(sym, {}).setdefault(k, {}).setdefault(side, [0, 0])
                e_[0] += 1
                e_[1] += 1 if win else 0
                a_ = agg[k][side]
                a_[0] += 1
                a_[1] += 1 if win else 0
    out_agg = {k: {sd: [v[0], (100.0 * v[1] / v[0]) if v[0] else None] for sd, v in agg[k].items()} for k in kinds}
    return {"n": nsym, "h": H, "ps": ps, "agg": out_agg, "base": (100.0 * up[1] / up[0]) if up[0] else None}


_mbt_cache = {}


def minbt_json(tf, rule):
    key = (tf, rule)
    c = _mbt_cache.get(key)
    if c and time.time() - c[0] < 150:
        return c[1]
    m1 = heat_live.get("m1") or {}
    series = {}
    for sym, d in m1.items():
        try:
            series[sym] = (list(d[0]), list(d[1])) if tf == 1 else _agg_min(d, tf)
        except Exception:
            continue
    r = _bt_run(series, ["c2" if rule == 0 else "c3"], 3)
    _mbt_cache[key] = (time.time(), r)
    return r


_eabt_cache = {"t": 0, "v": None, "c": 0}


def emabt_json():
    daily = heat_live.get("daily") or {}
    dopen = heat_live.get("dopen") or {}
    if _eabt_cache["v"] is not None and _eabt_cache["c"] == len(daily) and time.time() - _eabt_cache["t"] < 1800:
        return _eabt_cache["v"]
    series = {sym: (dopen.get(sym) or [], cl) for sym, cl in daily.items()}
    r = _bt_run(series, ["c200", "c3", "g"], 5)
    _eabt_cache.update({"t": time.time(), "v": r, "c": len(daily)})
    return r


_bt_cache = {"t": 0, "v": None}


def backtest_json():
    cnt = len(heat_live.get("daily") or {})
    if _bt_cache["v"] is not None and _bt_cache.get("c") == cnt and time.time() - _bt_cache["t"] < 1800:
        return _bt_cache["v"]
    r = backtest_stats()
    out = {"n": r["n"], "hz": list(r["hz"]), "rows": [], "base": [], "ps": r["ps"]}
    for side in ("B", "S"):
        for k in ("all", "rsi", "trend", "emx"):
            for hz in r["hz"]:
                v = r["agg"][side][k][hz]
                if v:
                    out["rows"].append([side, k, hz, len(v), round(sum(1 for x in v if x > 0) / len(v) * 100.0, 1), round(sum(v) / len(v), 2)])
    for hz in r["hz"]:
        v = r["base"][hz]
        if v:
            out["base"].append([hz, round(sum(1 for x in v if x > 0) / len(v) * 100.0, 1), round(sum(v) / len(v) * 100.0, 2)])
    if r["n"]:
        _bt_cache["v"], _bt_cache["t"], _bt_cache["c"] = out, time.time(), cnt
    return out


def backtest_html():
    r = backtest_stats()
    if not r["n"]:
        return "<p style='font:16px sans-serif;padding:16px'>Daily data not loaded yet. Try again in 5 minutes.</p>"
    names = {"all": "All signals", "emx": "Candle cross + EMA9/21 cross same day", "rsi": "RSI agrees (Bull 51+, Bear 49-)", "trend": "With EMA 200 trend"}
    h = ["<meta name=viewport content='width=device-width,initial-scale=1'><body style='font:14px sans-serif;padding:12px;max-width:560px;margin:auto'>"]
    h.append("<h2 style='margin:4px 0'>Backtest: EMA 9/21 candle cross</h2><div style='color:#666;font-size:12px'>%d stocks, about %d daily candles each. Win = price moved in the signal direction. Not advice; past results do not repeat." % (r["n"], 330))
    h.append("</div>")
    for side, title, col in (("B", "Bullish cross (buy)", "#087b42"), ("S", "Bearish cross (sell)", "#c52b2b")):
        h.append("<h3 style='color:%s;margin:14px 0 4px'>%s</h3><table style='width:100%%;border-collapse:collapse;font-size:13px'>" % (col, title))
        h.append("<tr style='color:#666'><td>Filter</td><td>Days</td><td>Signals</td><td>Win %</td><td>Avg %</td></tr>")
        for k in ("all", "emx", "rsi", "trend"):
            for hz in r["hz"]:
                v = r["agg"][side][k][hz]
                if v:
                    w = sum(1 for x in v if x > 0) / len(v) * 100.0
                    av = sum(v) / len(v)
                    h.append("<tr style='border-top:1px solid #eee'><td>%s</td><td>%d</td><td>%d</td><td><b>%.0f%%</b></td><td style='color:%s'>%+.2f</td></tr>" % (names[k] if hz == r["hz"][0] else "", hz, len(v), w, "#087b42" if av >= 0 else "#c52b2b", av))
    h.append("<h3 style='margin:14px 0 4px'>Baseline (any random day)</h3><table style='width:100%;font-size:13px'>")
    for hz in r["hz"]:
        v = r["base"][hz]
        if v:
            h.append("<tr><td>After %d day</td><td>up %.0f%% of the time</td><td>avg %+.2f%%</td></tr>" % (hz, sum(1 for x in v if x > 0) / len(v) * 100.0, sum(v) / len(v) * 100.0))
    h.append("</table><div style='color:#666;font-size:12px;margin-top:10px'>If a signal's win % is not clearly above the baseline, it adds little.</div></body>")
    return "".join(h)


def _bsv_update(sym, price, vol):
    """Tick rule: volume traded since the last poll counts as Buy if price rose, Sell if it fell
    (unchanged price keeps the last side). Counts start from server start / new day."""
    try:
        if price is None or vol is None:
            return [None, None]
        today = datetime.now(IST).strftime("%Y-%m-%d")
        store = heat_live.setdefault("bsv", {})
        st = store.get(sym)
        if st is None or st["d"] != today or vol < st["v"]:
            store[sym] = {"d": today, "p": price, "v": vol, "b": 0, "s": 0, "side": 0}
            return [0, 0]
        dv = vol - st["v"]
        if dv > 0:
            if price > st["p"]:
                st["side"] = 1
            elif price < st["p"]:
                st["side"] = -1
            if st["side"] >= 0:
                st["b"] += dv
            else:
                st["s"] += dv
        st["p"], st["v"] = price, vol
        return [st["b"], st["s"]]
    except Exception:
        return [None, None]


def _ema_series(vals, n):
    if len(vals) < n:
        return []
    k = 2.0 / (n + 1)
    e = sum(vals[:n]) / n
    out = [None] * (n - 1) + [e]
    for v in vals[n:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


EMA_FAST, EMA_SLOW = 9, 21


def _rsi_macd(cls):
    """[RSI14, MACD% of price, histogram% of price] on the last bar, or [None]*3."""
    try:
        if not cls or len(cls) < 40:
            return [None, None, None]
        g = l = 0.0
        for i in range(1, 15):
            d = cls[i] - cls[i - 1]
            g += max(d, 0.0)
            l += max(-d, 0.0)
        g /= 14.0
        l /= 14.0
        for i in range(15, len(cls)):
            d = cls[i] - cls[i - 1]
            g = (g * 13 + max(d, 0.0)) / 14.0
            l = (l * 13 + max(-d, 0.0)) / 14.0
        rsi = 100.0 if l == 0 else 100.0 - 100.0 / (1.0 + g / l)
        e12, e26 = _ema_series(cls, 12), _ema_series(cls, 26)
        macd = [a - b for a, b in zip(e12, e26) if a is not None and b is not None]
        sig = _ema_series(macd, 9)
        if not sig or sig[-1] is None:
            return [round(rsi, 1), None, None]
        last = cls[-1] or 1.0
        return [round(rsi, 1), round(macd[-1] / last * 100.0, 2), round((macd[-1] - sig[-1]) / last * 100.0, 2)]
    except Exception:
        return [None, None, None]


def _cross_lists(ops, cls, three=False):
    """Last bar may be live. Candle crossing both EMAs (9/21), or all of 9/21/50 when three=True: [ema_fast, ema_slow, 'B'|'S'|'', bars_since]."""
    if not cls or len(ops) != len(cls) or len(cls) < (52 if three else EMA_SLOW + 1):
        return None
    e1, e2 = _ema_series(cls, EMA_FAST), _ema_series(cls, EMA_SLOW)
    e3 = _ema_series(cls, 50) if three else e2
    last = len(cls) - 1
    typ, age = "", None
    for i in range(last, EMA_SLOW - 2, -1):
        a_, b_, c_ = e1[i], e2[i], e3[i]
        if a_ is None or b_ is None or c_ is None:
            break
        lo, hi = min(a_, b_, c_), max(a_, b_, c_)
        side = 0
        if ops[i] < lo and cls[i] > hi:
            side = 1
        elif ops[i] > hi and cls[i] < lo:
            side = -1
        if side:
            held = True
            for j in range(i + 1, last + 1):
                if e1[j] is None or e2[j] is None or e3[j] is None:
                    held = False
                    break
                if side == 1 and cls[j] <= max(e1[j], e2[j], e3[j]):
                    held = False
                    break
                if side == -1 and cls[j] >= min(e1[j], e2[j], e3[j]):
                    held = False
                    break
            if held:
                typ, age = ("B" if side == 1 else "S"), last - i
            break
    return [round(e1[-1], 2), round(e2[-1], 2), typ, age]


def _cross_one(ops, cls, n=200, back=5):
    """Candle crossing a single EMA(n): ['B'|'S'|'', bars_since]; must still hold on the same side."""
    if not cls or len(ops) != len(cls) or len(cls) < n + 1:
        return ["", None]
    e = _ema_series(cls, n)
    last = len(cls) - 1
    for i in range(last, max(n - 1, last - back) - 1, -1):
        if e[i] is None:
            break
        side = 1 if (ops[i] < e[i] and cls[i] > e[i]) else (-1 if (ops[i] > e[i] and cls[i] < e[i]) else 0)
        if side:
            for j in range(i + 1, last + 1):
                if e[j] is None or (side == 1 and cls[j] <= e[j]) or (side == -1 and cls[j] >= e[j]):
                    return ["", None]
            return ["B" if side == 1 else "S", last - i]
    return ["", None]


def _emx_last(cls):
    """EMA9 crossed EMA21 on the last bar: 'U' (up), 'D' (down) or ''."""
    try:
        if not cls or len(cls) < EMA_SLOW + 2:
            return ""
        e1, e2 = _ema_series(cls, EMA_FAST), _ema_series(cls, EMA_SLOW)
        a0, b0, a1, b1 = e1[-2], e2[-2], e1[-1], e2[-1]
        if None in (a0, b0, a1, b1):
            return ""
        gap = abs(cls[-1]) * 0.0001  # cross counts as soon as it starts (tiny gap only filters pure noise)
        if a0 <= b0 + 1e-9 and a1 - b1 > gap:
            return "U"
        if a0 >= b0 - 1e-9 and b1 - a1 > gap:
            return "D"
    except Exception:
        pass
    return ""


def _cross3(ops, cls):
    """Last candle opens beyond all of EMA9, EMA21, EMA50 and closes beyond all on the other side: 'B' / 'S' / ''."""
    try:
        if not cls or len(ops) != len(cls) or len(cls) < 52:
            return ""
        v = []
        for n in (EMA_FAST, EMA_SLOW, 50):
            e = _ema_series(cls, n)
            if not e or e[-1] is None:
                return ""
            v.append(e[-1])
        lo, hi = min(v), max(v)
        if ops[-1] < lo and cls[-1] > hi:
            return "B"
        if ops[-1] > hi and cls[-1] < lo:
            return "S"
    except Exception:
        pass
    return ""


def _emx3(cls, look=1):
    """EMA9 crossed BOTH EMA21 and EMA50 on one of the last `look` bars: 'U' (above both), 'D' (below both) or ''."""
    try:
        if not cls or len(cls) < 52 + look:
            return ""
        e1, e2, e3 = _ema_series(cls, EMA_FAST), _ema_series(cls, EMA_SLOW), _ema_series(cls, 50)
        if not e1 or not e2 or not e3:
            return ""
        for k in range(1, look + 1):
            a0, a1 = e1[-k - 1], e1[-k]
            b0, b1, c0, c1 = e2[-k - 1], e2[-k], e3[-k - 1], e3[-k]
            if None in (a0, a1, b0, b1, c0, c1):
                continue
            if a0 <= b0 and a1 > b1 and a0 <= c0 and a1 > c1:
                return "U"
            if a0 >= b0 and a1 < b1 and a0 >= c0 and a1 < c1:
                return "D"
    except Exception:
        pass
    return ""


def _gx(cls, look=3):
    """EMA50 vs EMA200 cross within the last `look` bars: [dir 'U'/'D'/'', bars_ago, ema50, ema200]."""
    try:
        if not cls or len(cls) < 202:
            return ["", None, None, None]
        e5, e2 = _ema_series(cls, 50), _ema_series(cls, 200)
        n = len(cls)
        for k in range(look):
            i = n - 1 - k
            a0, a1, b0, b1 = e5[i - 1], e5[i], e2[i - 1], e2[i]
            if None in (a0, a1, b0, b1):
                continue
            if a0 <= b0 and a1 > b1:
                return ["U", k, round(e5[-1], 2), round(e2[-1], 2)]
            if a0 >= b0 and a1 < b1:
                return ["D", k, round(e5[-1], 2), round(e2[-1], 2)]
        return ["", None, round(e5[-1], 2), round(e2[-1], 2)]
    except Exception:
        return ["", None, None, None]


def _e200(cls):
    if not cls or len(cls) < 200:
        return None
    e = _ema_series(cls, 200)
    return round(e[-1], 2) if e and e[-1] is not None else None


def _cross_info(closes, opens, ltp, today_open):
    """Daily timeframe, today's live candle appended."""
    if not opens or len(opens) != len(closes):
        opens = list(closes)
    t_open = today_open if today_open else (closes[-1] if closes else ltp)
    return _cross_lists(list(opens) + [t_open], list(closes) + [ltp])


def _agg_week(dates, opens, closes, today, t_open, ltp):
    """Weekly bars from daily history + today's live candle (ISO weeks)."""
    keys, wo, wc = [], [], []
    for d, o, c in list(zip(dates, opens, closes)) + [(today, t_open if t_open else ltp, ltp)]:
        try:
            k = datetime.strptime(d, "%Y-%m-%d").isocalendar()[:2]
        except Exception:
            continue
        if keys and keys[-1] == k:
            wc[-1] = c
        else:
            keys.append(k)
            wo.append(o)
            wc.append(c)
    return wo, wc


def _agg_month(dates, opens, closes, today, t_open, ltp):
    """Monthly bars from daily history + today's live candle (calendar months)."""
    keys, mo, mc = [], [], []
    for d, o, c in list(zip(dates, opens, closes)) + [(today, t_open if t_open else ltp, ltp)]:
        k = str(d)[:7]
        if len(k) != 7:
            continue
        if keys and keys[-1] == k:
            mc[-1] = c
        else:
            keys.append(k)
            mo.append(o)
            mc.append(c)
    return mo, mc


def _agg_3d(dates, opens, closes, today, t_open, ltp):
    """3-trading-day bars anchored to a fixed weekday count (stable from day to day)."""
    keys, bo, bc = [], [], []
    base = datetime(2020, 1, 6)
    for d, o, c in list(zip(dates, opens, closes)) + [(today, t_open if t_open else ltp, ltp)]:
        try:
            n = (datetime.strptime(d, "%Y-%m-%d") - base).days
        except Exception:
            continue
        k = ((n // 7) * 5 + min(n % 7, 4)) // 3
        if keys and keys[-1] == k:
            bc[-1] = c
        else:
            keys.append(k)
            bo.append(o)
            bc.append(c)
    return bo, bc


def _agg_2h(candles):
    """2-hour bars from 1-hour candles; slots counted from 09:15 IST."""
    keys, bo, bc = [], [], []
    for c in sorted(candles, key=lambda x: x[0]):
        dt = datetime.fromtimestamp(c[0] / 1000.0, IST)
        mins = dt.hour * 60 + dt.minute - (9 * 60 + 15)
        if mins < 0:
            continue
        k = (dt.strftime("%Y-%m-%d"), mins // 120)
        if keys and keys[-1] == k:
            bc[-1] = c[4] / 100.0
        else:
            keys.append(k)
            bo.append(c[1] / 100.0)
            bc.append(c[4] / 100.0)
    return bo, bc


def _fetch_candles(i, size, frm, now_ms, pages=6):
    allc = {}
    f2 = frm
    for _pg in range(pages):
        r = api.get_candles(i, size, f2, now_ms)
        part = (r or {}).get("candles") or []
        more = (r or {}).get("has_more")
        fresh = [c for c in part if c[0] not in allc]
        for c in part:
            allc[c[0]] = c
        if not more or not fresh:
            break
        f2 = max(c[0] for c in part) + 1
        time.sleep(0.6)
    return [allc[k] for k in sorted(allc)]


def w200_loop():
    """Long daily history (about 4.5 years) per stock, used for the weekly EMA 200."""
    done_day = ""
    while True:
        try:
            ids = dict(heat_live.get("ids") or {})
            today = datetime.now(IST).strftime("%Y-%m-%d")
            if api is None or not ids or not heat_live.get("dday") or done_day == today:
                time.sleep(30)
                continue
            now_ms = int(time.time() * 1000)
            frm = now_ms - 1700 * 86400 * 1000
            size = getattr(SahiAPI, "CANDLE_1D", "1d")
            store = heat_live.get("wk") or {}
            heat_live["wk"] = store
            n_ok = 0
            for sym, i in ids.items():
                for _ in range(3):
                    try:
                        cs = _fetch_candles(i, size, frm, now_ms, pages=20)
                        dts, ops, cls = [], [], []
                        for c in cs:
                            d = datetime.fromtimestamp(c[0] / 1000.0, IST).strftime("%Y-%m-%d")
                            if d != today:
                                dts.append(d)
                                ops.append(c[1] / 100.0)
                                cls.append(c[4] / 100.0)
                        store[sym] = [dts, ops, cls]
                        n_ok += 1
                        break
                    except Exception as exc:
                        low_ = str(exc).lower()
                        if "429" in low_ or "ratelimit" in low_:
                            time.sleep(15)
                        else:
                            heat_live["w200err"] = f"{type(exc).__name__}: {exc}"[:160]
                            break
                heat_live["w200n"] = n_ok
                time.sleep(0.7)
            done_day = today
        except Exception:
            time.sleep(60)


def _agg_1h(candles):
    """1-hour bars (slots counted from 09:15 IST, same as the broker chart): opens, closes."""
    keys, bo, bc = [], [], []
    for c in sorted(candles, key=lambda x: x[0]):
        dt = datetime.fromtimestamp(c[0] / 1000.0, IST)
        mins = dt.hour * 60 + dt.minute - (9 * 60 + 15)
        if mins < 0:
            continue
        k = (dt.strftime("%Y-%m-%d"), mins // 60)
        if keys and keys[-1] == k:
            bc[-1] = c[4] / 100.0
        else:
            keys.append(k)
            bo.append(c[1] / 100.0)
            bc.append(c[4] / 100.0)
    return bo, bc


def _h1_cached(sym, ltp):
    """1-hour EMA200 block + EMA9/21 + RSI/MACD/Hist (12 fields), recomputed at most every 15 s per stock."""
    empty = [None, "", None, "", None, None, None, None, None, None, None, None]
    try:
        h1 = (heat_live.get("h1") or {}).get(sym)
        if not h1 or len(h1[1]) < 202:
            return empty
        cache = heat_live.setdefault("h1c", {})
        key = (id(h1), len(h1[1]), int(time.time() // 15))
        hit = cache.get(sym)
        if hit and hit[0] == key:
            return hit[1]
        o, c = list(h1[0]), list(h1[1])
        if ltp and _market_hours():
            c[-1] = ltp
        blk = _m200_block(o, c)
        e9, e21 = _ema_series(c, EMA_FAST)[-1], _ema_series(c, EMA_SLOW)[-1]
        out = blk + [round(e9, 2) if e9 else None, round(e21, 2) if e21 else None] + _rsi_macd(c)
        cache[sym] = (key, out)
        return out
    except Exception:
        return empty


def h2_loop():
    """Refresh 1-hour candles for every stock (15 min in market hours, else 2 h) and keep 2-hour bars."""
    last = 0.0
    while True:
        try:
            ids = dict(heat_live.get("ids") or {})
            if api is None or not ids or not heat_live.get("dday"):
                time.sleep(20)
                continue
            gap = 900 if _market_hours() else 7200
            _got0 = heat_live.get("h2") or {}
            incomplete = bool(_got0) and len(_got0) < len(ids)
            gap_eff = 120 if incomplete else gap
            if last and time.time() - last < gap_eff:
                time.sleep(30)
                continue
            now_ms = int(time.time() * 1000)
            frm = now_ms - 110 * 86400 * 1000
            sizes = [heat_live.get("h1size")] if heat_live.get("h1size") else []
            for _s in (getattr(SahiAPI, "CANDLE_1H", None), getattr(SahiAPI, "CANDLE_60M", None), "1h", "60m", "1H", "60", "1hr", "hour"):
                if _s and _s not in sizes:
                    sizes.append(_s)
            got = heat_live.get("h2") or {}
            heat_live["h2"] = got
            n_ok = 0
            ntried = 0
            for sym, i in ids.items():
                if incomplete and sym in got:
                    continue
                for _ in range(3):
                    try:
                        cs = None
                        last_exc = None
                        for size in list(sizes):
                            try:
                                cs = _fetch_candles(i, size, frm, now_ms)
                                if cs and len(cs) > 20:
                                    if heat_live.get("h1size") != size:
                                        heat_live["h1size"] = size
                                        sizes[:] = [size] + [x for x in sizes if x != size]
                                    break
                                last_exc = RuntimeError("size %r returned %d candles" % (size, len(cs or [])))
                                cs = None
                            except Exception as e2:
                                low2 = str(e2).lower()
                                if "429" in low2 or "ratelimit" in low2:
                                    raise
                                last_exc = e2
                                cs = None
                        if cs is None:
                            raise last_exc or RuntimeError("no hourly candles")
                        heat_live["h2err"] = ""
                        o, c = _agg_2h(cs)
                        got[sym] = [o, c]
                        h1s = heat_live.setdefault("h1", {})
                        h1s[sym] = list(_agg_1h(cs))
                        n_ok += 1
                        break
                    except Exception as exc:
                        low_ = str(exc).lower()
                        if "429" in low_ or "ratelimit" in low_:
                            heat_live["h2err"] = "rate limit (429), retrying"
                            time.sleep(30)
                        else:
                            heat_live["h2err"] = f"{type(exc).__name__}: {exc}"[:160]
                            break
                heat_live["h2n"] = len(got)
                ntried += 1
                if n_ok == 0 and ntried >= 4:
                    break
                time.sleep(1.2)
            last = time.time() if n_ok else time.time() - gap + 300
            if len(got) >= len(ids):
                heat_live["h2err"] = ""
            if not n_ok and not heat_live.get("h2err"):
                heat_live["h2err"] = "no hourly candles returned"
        except Exception as exc_o:
            heat_live["h2err"] = ("loop: " + f"{type(exc_o).__name__}: {exc_o}")[:160]
            time.sleep(60)


def _agg_min_old(m1):
    """5-minute bars from 1-minute data: returns (opens, closes)."""
    ops, cls, key = [], [], None
    try:
        for o, c, t in zip(m1[0], m1[1], m1[2]):
            k = int(t) // 300000
            if k != key:
                key = k
                ops.append(o)
                cls.append(c)
            else:
                cls[-1] = c
    except Exception:
        pass
    return ops, cls


def _agg_min(m1, n):
    """n-minute bars from 1-minute data, aligned to the 09:15 IST session open: (opens, closes)."""
    ops, cls, key = [], [], None
    size = n * 60000
    try:
        for o, c, t in zip(m1[0], m1[1], m1[2]):
            k = (int(t) + 19800000 - 33300000) // size
            if k != key:
                key = k
                ops.append(o)
                cls.append(c)
            else:
                cls[-1] = c
    except Exception:
        pass
    return ops, cls


def _emx_look(cls, look=5):
    """EMA9 crossed EMA21 within the last `look` bars: 'U', 'D' or ''."""
    for k in range(look):
        try:
            f = _emx_last(cls[:len(cls) - k]) if k else _emx_last(cls)
        except Exception:
            f = ""
        if f:
            return f
    return ""


def _min_block(o, c):
    """(9/21/50 block of 8 fields, 9/21 extra of 3 fields) for one timeframe."""
    if not c or len(c) < 52:
        return [None, None, "", None, "", None, None, None], [ "", None, ""]
    b3 = _cross_lists(o, c, three=True) or [None, None, "", None]
    blk = list(b3) + [_emx3(c, 5)] + list(_rsi_macd(c))
    b2 = _cross_lists(o, c) or [None, None, "", None]
    return blk, [b2[2], b2[3], _emx_look(c, 5)]


def _minpack_cached(sym, m1):
    """Minute blocks for 1/5/15/30 min (9/21/50, 9/21 extras, EMA50); recomputed only when new 1-minute candles arrive."""
    cache = heat_live.setdefault("mpackc", {})
    key = (m1[2][-1], len(m1[2])) if (m1 and m1[2]) else None
    hit = cache.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    mblk, mext, m50 = [], [], []
    for nmin in (1, 5, 15, 30):
        if m1 and len(m1[1]) >= 52:
            oo, cc = (m1[0], m1[1]) if nmin == 1 else _agg_min(m1, nmin)
            bl, ex = _min_block(oo, cc)
            try:
                m50.append(round(_ema_series(cc, 50)[-1], 2) if len(cc) >= 52 else None)
            except Exception:
                m50.append(None)
        else:
            bl, ex = _min_block(None, None)
            m50.append(None)
        mblk.extend(bl)
        mext.extend(ex)
    out = (mblk, mext, m50)
    cache[sym] = (key, out)
    return out


M1_KEEP = 5600


def _m200_block(o, c):
    """EMA200 on minute candles: [ema200, candle-cross typ, age, 50/200 dir, ago, ema50, ema200]."""
    try:
        if not c or len(c) < 202:
            return [None, "", None, "", None, None, None]
        o, c = list(o), list(c)
        e2 = _ema_series(c, 200)[-1]
        x = _cross_one(o, c, 200, 5)
        g = _gx(c, 3)
        return [round(e2, 2) if e2 else None, x[0], x[1], g[0], g[1], g[2], g[3]]
    except Exception:
        return [None, "", None, "", None, None, None]


def _m200_cached(sym, m1):
    """Both 1-minute and 15-minute EMA200 blocks (14 fields), recomputed only when new candles arrive."""
    cache = heat_live.setdefault("m200c", {})
    key = (m1[2][-1], len(m1[2])) if (m1 and m1[2]) else None
    hit = cache.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    out = []
    for nmin in (1, 15):
        if m1 and len(m1[1]) >= 202:
            oo, cc = (m1[0], m1[1]) if nmin == 1 else _agg_min(m1, nmin)
            out.extend(_m200_block(oo, cc))
        else:
            out.extend([None, "", None, "", None, None, None])
    cache[sym] = (key, out)
    return out


def m1_loop():
    """1-minute candles for every stock (about every 3 minutes in market hours, else 2 h)."""
    last = 0.0
    while True:
        try:
            ids = dict(heat_live.get("ids") or {})
            if api is None or not ids or not heat_live.get("dday"):
                time.sleep(20)
                continue
            gap = 60 if _market_hours() else 7200
            if heat_live.get("m1") and time.time() - last < gap:
                time.sleep(15)
                continue
            now_ms = int(time.time() * 1000)
            size = getattr(SahiAPI, "CANDLE_1M", None) or getattr(SahiAPI, "CANDLE_1MIN", None) or "1m"
            got = heat_live.get("m1") or {}
            heat_live["m1"] = got
            n_ok = 0
            for sym, i in ids.items():
                for _ in range(3):
                    try:
                        old = got.get(sym)
                        if old and old[2]:
                            cs = _fetch_candles(i, size, old[2][-1] - 120000, now_ms, pages=3)
                            if cs:
                                lastt = old[2][-1]
                                for c in cs:
                                    if c[0] < lastt:
                                        continue
                                    if c[0] == lastt:
                                        old[0][-1], old[1][-1] = c[1] / 100.0, c[4] / 100.0
                                    else:
                                        old[0].append(c[1] / 100.0)
                                        old[1].append(c[4] / 100.0)
                                        old[2].append(int(c[0]))
                                        lastt = c[0]
                                for k in range(3):
                                    del old[k][:-M1_KEEP]
                                n_ok += 1
                                heat_live["m1err"] = ""
                        else:
                            cs = _fetch_candles(i, size, now_ms - 14 * 86400 * 1000, now_ms, pages=14)
                            cs = cs[-M1_KEEP:]
                            if cs:
                                got[sym] = [_array('d', [c[1] / 100.0 for c in cs]), _array('d', [c[4] / 100.0 for c in cs]), _array('q', [int(c[0]) for c in cs])]
                                n_ok += 1
                                heat_live["m1err"] = ""
                        break
                    except Exception as exc:
                        low_ = str(exc).lower()
                        if "429" in low_ or "ratelimit" in low_:
                            time.sleep(15)
                        else:
                            heat_live["m1err"] = f"{type(exc).__name__}: {exc}"[:160]
                            break
                heat_live["m1n"] = n_ok
                time.sleep(0.5)
            last = time.time()
        except Exception:
            time.sleep(60)


def daily_loop():
    """Once a day: download ~900 days of daily candles for every Nifty 50 stock (2 calls/s limit)."""
    while True:
        try:
            today = datetime.now(IST).strftime("%Y-%m-%d")
            ids = dict(heat_live.get("ids") or {})
            if api is None or not ids or heat_live.get("dday") == today:
                time.sleep(20)
                continue
            now_ms = int(time.time() * 1000)
            frm = now_ms - 900 * 86400 * 1000
            size = getattr(SahiAPI, "CANDLE_1D", "1d")
            got = {}
            gopen = {}
            heat_live["daily"] = got
            heat_live["dopen"] = gopen
            for sym, i in ids.items():
                for _ in range(3):
                    try:
                        allc = {}
                        f2 = frm
                        more = None
                        for _pg in range(6):
                            r = api.get_candles(i, size, f2, now_ms)
                            part = (r or {}).get("candles") or []
                            more = (r or {}).get("has_more")
                            fresh = [c for c in part if c[0] not in allc]
                            for c in part:
                                allc[c[0]] = c
                            if not more or not fresh:
                                break
                            f2 = max(c[0] for c in part) + 1
                            time.sleep(0.6)
                        cs = [allc[k] for k in sorted(allc)]
                        closes = []
                        opens_ = []
                        dts = []
                        his_ = []
                        los_ = []
                        for c in cs:
                            d = datetime.fromtimestamp(c[0] / 1000.0, IST).strftime("%Y-%m-%d")
                            if d != today:
                                closes.append(c[4] / 100.0)
                                opens_.append(c[1] / 100.0)
                                his_.append(c[2] / 100.0)
                                los_.append(c[3] / 100.0)
                                dts.append(d)
                            else:
                                heat_live.setdefault("topen", {})[sym] = c[1] / 100.0
                        got[sym] = closes
                        gopen[sym] = opens_
                        try:
                            pd_ = [c for c in cs if datetime.fromtimestamp(c[0] / 1000.0, IST).strftime("%Y-%m-%d") != today]
                            if pd_:
                                heat_live.setdefault("pivot", {})[sym] = round((pd_[-1][2] + pd_[-1][3] + pd_[-1][4]) / 3.0 / 100.0, 2)
                        except Exception:
                            pass
                        try:
                            vs_ = [float(c[5]) for c in cs if datetime.fromtimestamp(c[0] / 1000.0, IST).strftime("%Y-%m-%d") != today and len(c) > 5 and c[5]]
                            if len(vs_) >= 5:
                                heat_live.setdefault("avgv", {})[sym] = sum(vs_[-20:]) / len(vs_[-20:])
                        except Exception:
                            pass
                        heat_live.setdefault("ddates", {})[sym] = dts
                        heat_live.setdefault("dhl", {})[sym] = (his_, los_)
                        heat_live.setdefault("ddbg", {})[sym] = {"n": len(cs), "more": more, "first": dts[0] if dts else None, "last": dts[-1] if dts else None, "tail": [[d, round(x, 2)] for d, x in zip(dts[-8:], closes[-8:])]}
                        break
                    except Exception as exc:
                        low_ = str(exc).lower()
                        if "429" in low_ or "ratelimit" in low_:
                            time.sleep(15)
                        else:
                            break
                heat_live["dn"] = len(got)
                time.sleep(0.7)
            heat_live["daily"] = got
            if len(got) >= max(1, len(ids) // 2):
                heat_live["dday"] = today
            else:
                time.sleep(300)
        except Exception:
            time.sleep(60)



def heat_loop():
    ids = {}
    while True:
        wait = HEAT_SECONDS
        try:
            if api is None:
                time.sleep(3)
                continue
            if not _market_hours():
                wait = 120
            if not ids:
                miss = []
                for sym in UNIVERSE:
                    try:
                        lst = api.get_instruments_by_symbol(sym, SahiAPI.EXCHANGE_SEGMENT_NSE)
                        pick = None
                        for it in lst or []:
                            if isinstance(it, dict) and "EQ" in [str(v).upper() for v in it.values()]:
                                pick = it
                                break
                        if pick is None and lst:
                            pick = lst[0]
                        if pick and pick.get("id") is not None:
                            ids[sym] = int(pick["id"])
                        else:
                            miss.append(sym)
                    except Exception:
                        miss.append(sym)
                heat_live["missing"] = miss
                heat_live["ids"] = dict(ids)
                if not ids:
                    heat_live["err"] = "could not resolve stock ids"
                    time.sleep(60)
                    continue
            order = list(ids.items())
            data = {}
            for k in range(0, len(order), 100):
                resp = api.get_quotes([i for _, i in order[k:k + 100]])
                data.update((resp or {}).get("data") or {})
                if k + 100 < len(order):
                    time.sleep(1.2)
            heat_live["raw"] = {str(order[0][1]): data.get(str(order[0][1]))}
            rows = []
            for sym, i in order:
                q = data.get(str(i))
                r = _heat_row(sym, q) if q else None
                if r:
                    op_ = _qnum(q, "day_open", "open_price", "open")
                    op_ = op_ / 100.0 if op_ else (heat_live.get("topen") or {}).get(sym)
                    dcl = (heat_live.get("daily") or {}).get(sym) or []
                    dop = (heat_live.get("dopen") or {}).get(sym) or []
                    ci = _cross_info(dcl, dop, r[1], op_)
                    h2 = (heat_live.get("h2") or {}).get(sym)
                    c2 = _cross_lists(h2[0], h2[1]) if h2 else None
                    cw = None
                    wc = t3c = None
                    c3 = None
                    c4 = None
                    mc4 = None
                    dd = (heat_live.get("ddates") or {}).get(sym)
                    if dd and len(dd) == len(dcl) == len(dop):
                        today_s = datetime.now(IST).strftime("%Y-%m-%d")
                        wo, wc = _agg_week(dd, dop, dcl, today_s, op_, r[1])
                        cw = _cross_lists(wo, wc)
                        t3o, t3c = _agg_3d(dd, dop, dcl, today_s, op_, r[1])
                        c3 = _cross_lists(t3o, t3c)
                        mo4, mc4 = _agg_month(dd, dop, dcl, today_s, op_, r[1])
                        c4 = _cross_lists(mo4, mc4)
                    m1 = (heat_live.get("m1") or {}).get(sym)
                    mblk, mext, m50 = _minpack_cached(sym, m1)
                    e1d = _e200(list(dcl) + [r[1]]) if dcl else None
                    e2h = _e200(h2[1]) if h2 else None
                    e1w = e3d = None
                    try:
                        e1w = _e200(wc)
                        e3d = _e200(t3c)
                    except Exception:
                        pass
                    wkd = (heat_live.get("wk") or {}).get(sym)
                    w200 = [None, "", None]
                    wc2 = None
                    if wkd:
                        try:
                            today_w = datetime.now(IST).strftime("%Y-%m-%d")
                            wo2, wc2 = _agg_week(wkd[0], wkd[1], wkd[2], today_w, op_, r[1])
                            cx = _cross_one(wo2, wc2)
                            w200 = [_e200(wc2), cx[0], cx[1]]
                        except Exception:
                            pass
                    for blk in (ci, c2, cw, c3):
                        r.extend(blk if blk else [None, None, "", None])
                    r.extend([e1d, e2h, e1w, e3d])
                    if dcl and len(dcl) == len(dop):
                        r.extend(_cross_one(list(dop) + [op_ if op_ else dcl[-1]], list(dcl) + [r[1]]))
                    else:
                        r.extend(["", None])
                    r.extend(w200)
                    wlist = wc2 or wc
                    r.extend(_rsi_macd(list(dcl) + [r[1]]) if dcl else [None] * 3)
                    r.extend(_rsi_macd(h2[1]) if h2 else [None] * 3)
                    r.extend(_rsi_macd(t3c) if t3c else [None] * 3)
                    r.extend(_rsi_macd(wlist) if wlist else [None] * 3)
                    r.extend(_bsv_update(sym, r[1], r[6]))
                    av_ = (heat_live.get("avgv") or {}).get(sym)
                    r.append(round(r[6] / av_, 2) if (av_ and r[6]) else None)
                    hl_ = (heat_live.get("dhl") or {}).get(sym)
                    pv_m = pv_w = None
                    if hl_ and dd:
                        _t = datetime.now(IST).strftime("%Y-%m-%d")
                        pv_m = _pivot_prev(dd, hl_[0], hl_[1], list(dcl), "M", _t)
                        pv_w = _pivot_prev(dd, hl_[0], hl_[1], list(dcl), "W", _t)
                    r.extend([pv_m, pv_w, pv_m, None])
                    pv_d = None
                    try:
                        if hl_ and dcl and len(hl_[0]) == len(dcl):
                            pv_d = round((hl_[0][-1] + hl_[1][-1] + dcl[-1]) / 3.0, 2)
                    except Exception:
                        pv_d = None
                    r.append(pv_d)
                    r.extend([
                        _emx_look(list(dcl) + [r[1]], 3) if dcl else "",
                        _emx_last(h2[1]) if h2 else "",
                        _emx_last(t3c) if t3c else "",
                        _emx_last(wc) if wc else "",
                    ])
                    r.append(_cross3(list(dop) + [op_ if op_ else dcl[-1]], list(dcl) + [r[1]]) if (dcl and len(dcl) == len(dop)) else "")
                    r.append(_emx3(list(dcl) + [r[1]]) if dcl else "")
                    r.extend(_gx(list(dcl) + [r[1]]) if dcl else ["", None, None, None])
                    r.extend(_gx(wc2) if wc2 else ["", None, None, None])
                    r.extend(c4 if c4 else [None, None, "", None])
                    r.append(_emx_last(mc4) if mc4 else "")
                    r.extend(_rsi_macd(mc4) if mc4 else [None] * 3)
                    r.extend(mblk)
                    r.extend(mext)
                    r.extend(m50)
                    r.append(round((dcl[-1] / dcl[-2] - 1) * 100, 2) if (len(dcl) >= 2 and dcl[-2]) else None)
                    r.extend(_m200_cached(sym, m1))
                    r.extend(_h1_cached(sym, r[1]))
                    heat_live["brk0"] = len(r)
                    try:
                        _hh = (heat_live.get("dhl") or {}).get(sym)
                        if _hh and len(_hh[0]) >= 5:
                            r.extend([round(max(_hh[0][-20:]), 2), round(min(_hh[1][-20:]), 2), round(av_, 0) if av_ else None])
                            if len(_hh[0]) >= 30:
                                r.extend([round(max(_hh[0][-50:]), 2), round(min(_hh[1][-50:]), 2)])
                            else:
                                r.extend([None, None])
                        else:
                            r.extend([None, None, None, None, None])
                    except Exception:
                        r.extend([None] * max(0, heat_live.get("brk0", 150) + 5 - len(r)))
                    rows.append(r)
            if rows:
                heat_live["rows"] = rows
                heat_live["ts"] = time.time()
                heat_live["err"] = ""
            else:
                heat_live["err"] = "no quotes in response (see /rawheat)"
        except Exception as exc:
            heat_live["err"] = f"{type(exc).__name__}: {exc}"[:200]
            low_ = heat_live["err"].lower()
            wait = 30 if ("429" in low_ or "ratelimit" in low_) else 10
        time.sleep(max(1.5, wait))



def main():
    required = ("SAHI_KEY_ID", "SAHI_SECRET")
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))

    threading.Thread(target=poll_loop, daemon=True).start()
    threading.Thread(target=keep_alive, daemon=True).start()
    threading.Thread(target=fast_spot_loop, daemon=True).start()
    threading.Thread(target=signal_loop, daemon=True).start()
    threading.Thread(target=heat_loop, daemon=True).start()
    threading.Thread(target=daily_loop, daemon=True).start()
    threading.Thread(target=w200_loop, daemon=True).start()
    threading.Thread(target=h2_loop, daemon=True).start()
    threading.Thread(target=m1_loop, daemon=True).start()
    if DHAN_CLIENT_ID and DHAN_TOKEN:
        threading.Thread(target=dhan_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"NIFTY Quick OI dashboard listening on port {PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
