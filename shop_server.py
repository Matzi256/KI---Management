"""Shop-Server: liefert die Website aus und beantwortet ihre Empfehlungs-Anfragen.

Start:  python shop_server.py   ->  http://localhost:8000

- A/B-Test: Besucher werden per Hash in Variante A (Top-Seller-Baseline) oder B (KI-System) eingeteilt
- Tracking nur mit Einwilligung (§ 25 TDDDG): Impressions, Klicks, In-den-Warenkorb, Bestellungen
  landen in Global Fashion/shop.db
- Bestellungen eingeloggter Kunden werden Teil ihrer Historie und fließen in neue Empfehlungen ein
- Steuerung durch das Category Management (λ, Sperr- und Push-Liste) liegt ebenfalls in shop.db und
  wird bei jeder Anfrage gelesen; gepflegt wird sie in der internen Sicht (produkte_ui.py)
"""
import hashlib
import json
import os
import sqlite3
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
from empfehlungen import GRATIS_VERSAND, LAMBDA_MAX, LAMBDA_STANDARD, TOP_N, Engine

base = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(base, "Global Fashion", "shop.db")
PORT = 8000

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts TEXT, visitor TEXT, customer INTEGER,
    variant TEXT, type TEXT, placement TEXT, product INTEGER, value REAL);
CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, order_id TEXT, ts TEXT, visitor TEXT, customer INTEGER,
    variant TEXT, product INTEGER, size TEXT, qty INTEGER, price REAL, placement TEXT);
CREATE TABLE IF NOT EXISTS steuerung (schluessel TEXT PRIMARY KEY, wert TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS listen (product INTEGER, liste TEXT, ts TEXT, PRIMARY KEY (product, liste));
"""
LISTEN = ("sperre", "push")


def db():
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    return con


def lade_steuerung():
    """λ sowie Sperr- und Push-Liste, wie sie das Category Management freigegeben hat."""
    with db() as con:
        row = con.execute("SELECT wert FROM steuerung WHERE schluessel = 'lambda'").fetchone()
        listen = {name: {p for (p,) in con.execute("SELECT product FROM listen WHERE liste = ?", (name,))}
                  for name in LISTEN}
    lam = min(max(float(row[0]), 0.0), LAMBDA_MAX) if row else LAMBDA_STANDARD
    return lam, listen["sperre"], listen["push"]


def speichere_lambda(lam):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO steuerung VALUES ('lambda', ?, ?)",
                    (str(min(max(float(lam), 0.0), LAMBDA_MAX)), pd.Timestamp.now().isoformat(timespec="seconds")))


def setze_liste(product, liste, an=True):
    with db() as con:
        if an:
            con.execute("INSERT OR REPLACE INTO listen VALUES (?, ?, ?)",
                        (int(product), liste, pd.Timestamp.now().isoformat(timespec="seconds")))
        else:
            con.execute("DELETE FROM listen WHERE product = ? AND liste = ?", (int(product), liste))


def variante(visitor):
    return "AB"[hashlib.md5(visitor.encode()).digest()[0] % 2]


def web_kaeufe(customer):
    """Bestellungen aus dem Web-Shop als zusätzliche Historie [(product, size, timestamp)]."""
    if not customer:
        return None
    with db() as con:
        rows = con.execute("SELECT product, size, ts FROM orders WHERE customer = ?", (customer,)).fetchall()
    return [(p, s, pd.Timestamp(ts)) for p, s, ts in rows] or None


BASELINE_GRUND = "Bestseller right now"


class Shop:
    def __init__(self):
        print("Lade Engine ...")
        self.e = Engine(datum=pd.Timestamp.today())
        self.lock = threading.Lock()
        # Demo-Logins: aktive Kunden mit mehreren Käufen
        h = pd.Series(self.e.h_cust).value_counts()
        self.demo = h[h.between(8, 20)].sample(200, random_state=7).index.tolist()

    def sync(self):
        self.e.steuerung(*lade_steuerung())

    def kunde(self, cid):
        if cid not in self.e.kunden.index:
            return None
        ctx = self.e.kontext(cid, extra=web_kaeufe(cid))
        k = ctx.get("kunde", {})
        return {"id": cid, "name": k.get("name"), "country": k.get("Country"), "gender": k.get("Gender"),
                "age": k.get("alter"), "orders": len(ctx["gekauft"])}

    def ki(self, df):
        """Empfohlene IDs und Begründungen (ohne wirtschaftliche Details) für die Website."""
        top = df[df["status"] == "empfohlen"].sort_values("rang")
        return top.index.tolist(), {int(i): g for i, g in top["grund_en"].items()}

    def home(self, variant, customer, country):
        e = self.e
        if customer and customer in e.kunden.index:
            extra = web_kaeufe(customer)
            name = e.kunden.at[customer, "Name"].split()[0]
            if variant == "B":
                ids, gruende = self.ki(e.fuer_kunde(customer, 12, extra=extra))
                return {"title": f"Picked for you, {name}", "sub": "Based on everything you've bought with us.",
                        "products": ids, "reasons": gruende, "ai": True}
            ctx = e.kontext(customer, extra=extra)
            return {"title": f"Bestsellers for you, {name}", "sub": "Our most-loved styles right now.",
                    "products": e.baseline_topseller(ctx, 12), "ai": False}
        if variant == "B" and country:
            ids, _ = e.fuer_segment({"Country": country})
            return {"title": "Popular near you", "sub": "What customers in your country are buying.",
                    "products": ids, "ai": True}
        return {"title": "Trending now", "sub": "Our most-loved styles right now.",
                "products": e.baseline_topseller(e.kontext(), 12), "ai": False}

    def produkt(self, variant, pid, customer):
        e = self.e
        extra = web_kaeufe(customer)
        if variant == "B":
            ids, gruende = self.ki(e.fuer_produkt(pid, customer, n=TOP_N, extra=extra))
        else:
            ids = e.baseline_topseller(e.kontext(customer, items=[pid], extra=extra), TOP_N)
            gruende = {i: BASELINE_GRUND for i in ids}
        return {"bundle": ids[:2], "also": ids[2:TOP_N], "reasons": gruende, "ai": variant == "B"}

    def warenkorb(self, variant, items, total, customer):
        e = self.e
        items = [i for i in items if 0 < i < e.N]
        out = {"free_shipping": GRATIS_VERSAND, "missing": round(max(0.0, GRATIS_VERSAND - total), 2),
               "look": [], "reasons": {}, "ai": variant == "B"}
        if not items:
            return out
        extra = web_kaeufe(customer)
        if variant == "B":
            out["look"], out["reasons"] = self.ki(e.fuer_warenkorb(items, customer, TOP_N, extra=extra))
        else:
            out["look"] = e.baseline_topseller(e.kontext(customer, items=items, extra=extra), TOP_N)
            out["reasons"] = {i: BASELINE_GRUND for i in out["look"]}
        return out


class Handler(SimpleHTTPRequestHandler):
    shop: Shop = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=base, **kwargs)

    def log_message(self, fmt, *args):
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data, default=lambda o: o.item() if isinstance(o, np.generic) else str(o)).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def with_products(self, data, *keys):
        ids = {i for k in keys for i in data.get(k, [])}
        data["catalog"] = self.shop.e.web_produkte(sorted(ids))
        return data

    def do_GET(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            # nur die Website selbst ausliefern, keine Daten oder Skripte des Projekts
            if url.path in ("/", "/index.html") or url.path.startswith("/assets/"):
                return super().do_GET()
            return self.send_error(404)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        parts = url.path.strip("/").split("/")[1:]
        customer = int(q["customer"]) if q.get("customer", "").isdigit() else None
        variant = q.get("variant") if q.get("variant") in ("A", "B") else variante(q.get("visitor", ""))
        s = self.shop
        try:
            with s.lock:
                s.sync()
                if parts == ["session"]:
                    return self.send_json({"variant": variant})
                if parts == ["demo-customers"]:
                    ids = np.random.default_rng().choice(s.demo, 6, replace=False)
                    return self.send_json([s.kunde(int(i)) for i in ids])
                if len(parts) == 2 and parts[0] == "customer" and parts[1].isdigit():
                    k = s.kunde(int(parts[1]))
                    return self.send_json(k) if k else self.send_json({"error": "unknown customer"}, 404)
                if parts == ["home"]:
                    return self.send_json(self.with_products(s.home(variant, customer, q.get("country")), "products"))
                if len(parts) == 2 and parts[0] == "product" and parts[1].isdigit():
                    data = s.produkt(variant, int(parts[1]), customer)
                    return self.send_json(self.with_products(data, "bundle", "also"))
                if parts == ["products"]:
                    ids = [int(i) for i in q.get("ids", "").split(",") if i.isdigit() and 0 < int(i) < s.e.N]
                    return self.send_json({"catalog": s.e.web_produkte(ids)})
        except Exception as ex:  # Fehler der Engine nicht als Absturz an die Website geben
            return self.send_json({"error": str(ex)}, 500)
        self.send_error(404)

    def do_POST(self):
        url = urlparse(self.path)
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
        except json.JSONDecodeError:
            return self.send_json({"error": "bad json"}, 400)
        visitor = str(data.get("visitor", ""))[:64]
        customer = data.get("customer") if isinstance(data.get("customer"), int) else None
        variant = data.get("variant") if data.get("variant") in ("A", "B") else variante(visitor)
        consent = data.get("consent") is True
        now = pd.Timestamp.now().isoformat(timespec="seconds")
        s = self.shop

        if url.path == "/api/cart":
            items = [int(i) for i in data.get("items", []) if str(i).isdigit()]
            try:
                with s.lock:
                    s.sync()
                    out = s.warenkorb(variant, items, float(data.get("total", 0)), customer)
            except Exception as ex:
                return self.send_json({"error": str(ex)}, 500)
            return self.send_json(self.with_products(out, "look"))

        if url.path == "/api/event":
            if not consent:  # Tracking nur mit Einwilligung
                return self.send_json({"ok": False, "reason": "no consent"})
            with db() as con:
                con.execute("INSERT INTO events (ts, visitor, customer, variant, type, placement, product, value) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (now, visitor, customer, variant, str(data.get("type"))[:20],
                             str(data.get("placement") or "")[:20] or None, data.get("product"), data.get("value")))
            return self.send_json({"ok": True})

        if url.path == "/api/order":
            # Die Bestellung selbst wird immer gespeichert (Vertrag); welche Empfehlung zum Kauf führte
            # und das Bestell-Ereignis für die Auswertung nur mit Einwilligung.
            items = data.get("items", [])
            order_id = f"WEB-{int(time.time() * 1000)}"
            with db() as con:
                con.executemany("INSERT INTO orders (order_id, ts, visitor, customer, variant, product, size, qty, "
                                "price, placement) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                [(order_id, now, visitor, customer, variant, int(i["id"]), str(i.get("size")),
                                  int(i.get("qty", 1)), float(i.get("price", 0)),
                                  i.get("placement") if consent else None)
                                 for i in items])
                if consent:
                    con.execute("INSERT INTO events (ts, visitor, customer, variant, type, value) "
                                "VALUES (?, ?, ?, ?, ?, ?)",
                                (now, visitor, customer, variant, "order", float(data.get("total", 0))))
            return self.send_json({"order_id": order_id})
        self.send_error(404)


if __name__ == "__main__":
    Handler.shop = Shop()
    db().close()
    print(f"Shop läuft auf http://localhost:{PORT}  (Strg+C beendet)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
