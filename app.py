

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
