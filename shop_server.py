"""Shop-Server: liefert die Website aus und beantwortet ihre Empfehlungs-Anfragen.

Start:  python shop_server.py   ->  http://localhost:8000

- A/B-Test: Besucher werden per Hash in Variante A (Bestseller, Kontrolle) oder B (Engine) eingeteilt
- Tracking: Impressions, Klicks, In-den-Warenkorb, Bestellungen landen in Global Fashion/shop.db
- Bestellungen eingeloggter Kunden werden Teil ihrer Historie und fließen in neue Empfehlungen ein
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
from empfehlungen import BUNDLE_RABATT, GRATIS_VERSAND, Engine

base = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(base, "Global Fashion", "shop.db")
PORT = 8000

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts TEXT, visitor TEXT, customer INTEGER,
    variant TEXT, type TEXT, placement TEXT, product INTEGER, value REAL);
CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, order_id TEXT, ts TEXT, visitor TEXT, customer INTEGER,
    variant TEXT, product INTEGER, size TEXT, qty INTEGER, price REAL, placement TEXT);
"""


def db():
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    return con


def variante(visitor):
    return "AB"[hashlib.md5(visitor.encode()).digest()[0] % 2]


def web_kaeufe(customer):
    """Bestellungen aus dem Web-Shop als zusätzliche Historie [(product, size, timestamp)]."""
    if not customer:
        return None
    with db() as con:
        rows = con.execute("SELECT product, size, ts FROM orders WHERE customer = ?", (customer,)).fetchall()
    return [(p, s, pd.Timestamp(ts)) for p, s, ts in rows] or None


class Shop:
    def __init__(self):
        print("Lade Engine ...")
        self.e = Engine(datum=pd.Timestamp.today())
        self.lock = threading.Lock()
        # Demo-Logins: aktive Kunden mit mehreren Käufen
        h = pd.Series(self.e.h_cust).value_counts()
        self.demo = h[h.between(8, 20)].sample(200, random_state=7).index.tolist()

    def kunde(self, cid):
        if cid not in self.e.kunden.index:
            return None
        ctx = self.e.kontext(cid, extra=web_kaeufe(cid))
        k = ctx.get("kunde", {})
        return {"id": cid, "name": k.get("name"), "country": k.get("Country"), "gender": k.get("Gender"),
                "age": k.get("alter"), "orders": len(ctx["gekauft"])}

    def home(self, variant, customer, country):
        e = self.e
        if customer and customer in e.kunden.index:
            extra = web_kaeufe(customer)
            name = e.kunden.at[customer, "Name"].split()[0]
            if variant == "B":
                ids = e.top(e.fuer_kunde(customer, 12, extra=extra))
                return {"title": f"Picked for you, {name}", "sub": "Based on everything you've bought with us.",
                        "products": ids}
            gekauft = e.kontext(customer, extra=extra)["gekauft"]
            return {"title": f"Bestsellers for you, {name}", "sub": "Our most-loved styles right now.",
                    "products": e.bestseller(12, ausser=gekauft)}
        if variant == "B" and country:
            ids, _ = e.fuer_segment({"Country": country})
            return {"title": "Popular near you", "sub": "What customers in your country are buying.", "products": ids}
        return {"title": "Trending now", "sub": "Our most-loved styles right now.", "products": e.bestseller(12)}

    def produkt(self, variant, pid, customer):
        e = self.e
        extra = web_kaeufe(customer)
        if variant == "B":
            df = e.fuer_produkt(pid, customer, n=6, extra=extra)
            ids = e.top(df)
        else:
            gekauft = e.kontext(customer, extra=extra)["gekauft"] if customer else set()
            ids = e.bestseller(6, ausser=gekauft | {pid}, kategorien=[e.prod_cat[pid]],
                               ohne_subs=[e.prod_sub[pid]])
        return {"bundle": ids[:2], "also": ids[2:6], "bundle_discount": BUNDLE_RABATT}

    def warenkorb(self, variant, items, total, customer):
        e = self.e
        items = [i for i in items if 0 < i < e.N]
        fehlt = max(0.0, GRATIS_VERSAND - total)
        out = {"free_shipping": GRATIS_VERSAND, "missing": round(fehlt, 2), "look": [], "addons": []}
        if not items:
            return out
        extra = web_kaeufe(customer)
        if variant == "B":
            out["look"] = e.top(e.fuer_warenkorb(items, customer, 3, extra=extra))
            if fehlt > 0:
                addons = e.top(e.addons(items, fehlt * 1.6, customer, 12, extra=extra))
        else:
            subs = set(e.prod_sub[items].tolist())
            out["look"] = e.bestseller(3, ausser=items, ohne_subs=subs)
            if fehlt > 0:
                addons = e.bestseller(12, ausser=items, budget=fehlt * 1.6)
        if fehlt > 0:
            # günstige Ergänzungen, die die Lücke zum Gratis-Versand schließen
            addons = [i for i in addons if i not in out["look"]]
            schliessen = [i for i in addons if e.price[i] >= fehlt]
            out["addons"] = (schliessen + [i for i in addons if i not in schliessen])[:3]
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
        now = pd.Timestamp.now().isoformat(timespec="seconds")
        s = self.shop

        if url.path == "/api/cart":
            items = [int(i) for i in data.get("items", []) if str(i).isdigit()]
            with s.lock:
                out = s.warenkorb(variant, items, float(data.get("total", 0)), customer)
            return self.send_json(self.with_products(out, "look", "addons"))

        if url.path == "/api/event":
            with db() as con:
                con.execute("INSERT INTO events (ts, visitor, customer, variant, type, placement, product, value) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (now, visitor, customer, variant, str(data.get("type"))[:20],
                             str(data.get("placement") or "")[:20] or None, data.get("product"), data.get("value")))
            return self.send_json({"ok": True})

        if url.path == "/api/order":
            items = data.get("items", [])
            order_id = f"WEB-{int(time.time() * 1000)}"
            with db() as con:
                con.executemany("INSERT INTO orders (order_id, ts, visitor, customer, variant, product, size, qty, "
                                "price, placement) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                [(order_id, now, visitor, customer, variant, int(i["id"]), str(i.get("size")),
                                  int(i.get("qty", 1)), float(i.get("price", 0)), i.get("placement"))
                                 for i in items])
                con.execute("INSERT INTO events (ts, visitor, customer, variant, type, value) VALUES (?, ?, ?, ?, ?, ?)",
                            (now, visitor, customer, variant, "order", float(data.get("total", 0))))
            return self.send_json({"order_id": order_id})
        self.send_error(404)


if __name__ == "__main__":
    Handler.shop = Shop()
    db().close()
    print(f"Shop läuft auf http://localhost:{PORT}  (Strg+C beendet)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
