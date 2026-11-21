"""Cross-Selling-Engine nach Vorgehensweise(Claude).txt.

1. Kandidaten aus mehreren Quellen (Unterkategorie-Regeln, Item-to-Item-CF über Kundenhistorien,
   Markov-Kette der Unterkategorien, Content-Ähnlichkeit, Segment-Bestseller per Naive Bayes, Kampagnen)
2. Ranking mit einem gelernten Modell (logistische Regression in numpy)
3. Geschäftsregeln (Komplemente statt Substitute, nichts doppelt, Größe, Retouren, Vielfalt)
4. Offline-Evaluation mit Zeit-Split gegen Bestseller-Baseline

Einmalig bauen und evaluieren:  python empfehlungen.py
"""
import json
import os
import re
import numpy as np
import pandas as pd
from kunden import lade_kaeufe, lade_kunden
from klassifikation import trainiere

base = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(base, "Global Fashion")
CACHE = os.path.join(DATA, "engine")
WEB_DATA = os.path.join(base, "assets", "data.js")

FX_USD = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "CNY": 0.14}
TRAIN_CUTOFF = pd.Timestamp("2024-11-01")   # Training: Historie bis hier, Label = Käufe der nächsten 30 Tage
TEST_CUTOFF = pd.Timestamp("2025-02-01")    # Test: 2025
LABEL_TAGE = 30
POP_TAGE = 90
CF_TOP, CONTENT_TOP = 50, 30
MAX_PRO_SUB = 2               # Vielfalt: höchstens 2 Empfehlungen je Unterkategorie
RETOUREN_QUANTIL = 0.95       # Produkte über diesem Quantil der Retourenquote werden nicht empfohlen
GRATIS_VERSAND = 75.0         # Versandkostenfrei ab diesem Warenkorbwert (USD)
BUNDLE_RABATT = 0.10

FEATURES = ["cf", "subregel", "sequenz", "content", "profil", "popularitaet", "preis", "marge",
            "rabatt", "retouren", "groesse", "kategorie_anteil", "sub_anteil"]
QUELLEN = ["CF", "Sub-Regel", "Sequenz", "Content", "Segment", "Bestseller", "Kampagne"]


def cache(name):
    os.makedirs(CACHE, exist_ok=True)
    return os.path.join(CACHE, name)


def altersgruppe(alter):
    lower = (np.asarray(alter) // 10 * 10).astype(int)
    return np.char.add(np.char.add(lower.astype(str), "-"), (lower + 10).astype(str))


# ---------------------------------------------------------------- Produkte

def lade_produkte():
    """Produkttabelle mit Preis (USD), Kosten, Absatz, Retourenquote und Größen; Index = Product ID."""
    path = cache("produkte.pkl")
    if os.path.exists(path):
        return pd.read_pickle(path)
    p = pd.read_csv(os.path.join(DATA, "products.csv"), index_col="Product ID")
    t = pd.read_csv(os.path.join(DATA, "transactions.csv"),
                    usecols=["Product ID", "Unit Price", "Currency", "Quantity", "Transaction Type"])
    t["usd"] = t["Unit Price"] * t["Currency"].map(FX_USD)
    max_usd = t[t["Currency"] == "USD"].groupby("Product ID")["Unit Price"].max()
    max_usd = max_usd.reindex(p.index).fillna(t.groupby("Product ID")["usd"].max())
    sales = t[t["Transaction Type"] == "Sale"]

    # Preise der Website übernehmen, sonst dieselbe Rundung (Listenpreis ≈ höchster USD-Preis + 6 %, auf .99)
    s = open(WEB_DATA, encoding="utf-8").read()
    web = pd.DataFrame(json.loads(s[s.index("{"):s.rstrip().rstrip(";").rindex("}") + 1])["products"])
    web_price = web.set_index("id")["price"]

    df = pd.DataFrame({
        "cat": p["Category"], "sub": p["Sub Category"], "name": p["Description EN"], "de": p["Description DE"],
        "color": p["Color"].where(p["Color"].notna(), None),
        "sizes": p["Sizes"].fillna("One size").str.split("|"),
        "cost": p["Production Cost"],
        "price": web_price.reindex(p.index).fillna(np.ceil(max_usd * 1.06) - 0.01).round(2),
        "sold": sales.groupby("Product ID")["Quantity"].sum().reindex(p.index).fillna(0).astype(int),
        "ret": (t[t["Transaction Type"] == "Return"].groupby("Product ID").size()
                / sales.groupby("Product ID").size()).reindex(p.index).fillna(0).round(3),
    })
    df["key"] = df["cat"] + " · " + df["sub"]
    df.to_pickle(path)
    return df


def lade_rabatte():
    d = pd.read_csv(os.path.join(DATA, "discounts.csv"), parse_dates=["Start", "End"])
    d["key"] = d["Category"] + " · " + d["Sub Category"]
    return d


def rabatte_am(datum, produkte, rabatte):
    """Rabatt je Produkt an einem Datum. Kampagnen wiederholen sich jährlich: spätere Daten werden
    auf das letzte vollständige Kampagnenjahr projiziert (wie auf der Website)."""
    letztes_jahr = rabatte["Start"].dt.year.max() - 1
    if datum > rabatte["End"].max():
        datum = pd.Timestamp(year=letztes_jahr, month=datum.month, day=min(datum.day, 28))
    aktiv = rabatte[(rabatte["Start"] <= datum) & (rabatte["End"] >= datum)]
    pct = pd.Series(0.0, index=produkte.index)
    if aktiv["Category"].isna().any():  # Kampagne ohne Kategorie gilt im ganzen Shop
        pct[:] = aktiv["Discont"].max()
    by_key = aktiv.dropna(subset=["Category"]).groupby("key")["Discont"].max()
    return np.maximum(pct, produkte["key"].map(by_key).fillna(0)).to_numpy()


# ---------------------------------------------------------------- Artefakte je Stichtag

def csr_top(a, b, w, n_items, top):
    """Nachbarlisten als CSR (indptr, Nachbar, Gewicht), je Produkt die `top` stärksten."""
    order = np.lexsort((-w, a))
    a, b, w = a[order], b[order], w[order]
    rank = np.arange(len(a)) - np.searchsorted(a, a)
    keep = rank < top
    a, b, w = a[keep], b[keep], w[keep]
    indptr = np.zeros(n_items + 2, dtype=np.int64)
    np.add.at(indptr, a + 1, 1)
    return np.cumsum(indptr), b.astype(np.int32), w.astype(np.float32)


def item_cf(cust, prod, n_items):
    """Item-to-Item-CF: Kosinus-Ähnlichkeit gemeinsamer Käufe über die ganze Kundenhistorie."""
    pairs = pd.DataFrame({"c": cust, "p": prod}).drop_duplicates().sort_values("c")
    sizes = pairs.groupby("c").size()
    pairs = pairs[pairs["c"].map(sizes).between(2, 50)]  # Vielkäufer verzerren sonst die Ähnlichkeit
    k_of = pairs["c"].map(sizes).to_numpy()
    items = pairs["p"].to_numpy()
    keys = []
    # Kunden nach Historiengröße k bündeln und alle Paare i<j vektorisiert erzeugen
    order = np.argsort(k_of, kind="stable")
    items, k_of = items[order], k_of[order]
    for k in np.unique(k_of):
        block = items[k_of == k].reshape(-1, k)
        i, j = np.triu_indices(k, 1)
        x, y = block[:, i].ravel(), block[:, j].ravel()
        keys.append(np.minimum(x, y).astype(np.int64) * 100000 + np.maximum(x, y))
    keys, counts = np.unique(np.concatenate(keys), return_counts=True)
    keep = counts >= 2
    keys, counts = keys[keep], counts[keep]
    a, b = keys // 100000, keys % 100000
    n = np.bincount(pairs["p"], minlength=n_items + 1).astype(float)
    sim = counts / np.sqrt(n[a] * n[b])
    return csr_top(np.concatenate([a, b]), np.concatenate([b, a]), np.concatenate([sim, sim]), n_items, CF_TOP)


def content_aehnlichkeit(produkte):
    """TF-IDF auf den englischen Beschreibungen (+ Farbe), Kosinus innerhalb derselben Kategorie."""
    path = cache("content.pkl")
    if os.path.exists(path):
        return pd.read_pickle(path)
    stop = {"with", "and", "the", "for", "men", "women", "kids", "from"}
    texts = (produkte["name"].fillna("") + " " + produkte["color"].fillna("")).str.lower()
    tokens = [sorted({w for w in re.findall(r"[a-z]{3,}", t) if w not in stop}) for t in texts]
    vocab = {w: i for i, w in enumerate(sorted({w for ts in tokens for w in ts}))}
    X = np.zeros((len(produkte), len(vocab)), dtype=np.float32)
    for r, ts in enumerate(tokens):
        X[r, [vocab[w] for w in ts]] = 1
    X *= np.log(len(X) / (1 + X.sum(0)))
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    ids = produkte.index.to_numpy()
    cats = produkte["cat"].to_numpy()
    A, B, W = [], [], []
    for s in range(0, len(X), 1000):
        S = X[s:s + 1000] @ X.T
        S[cats[s:s + 1000, None] != cats[None, :]] = 0
        S[np.arange(len(S)), np.arange(s, s + len(S))] = 0
        top = np.argpartition(-S, CONTENT_TOP, axis=1)[:, :CONTENT_TOP]
        A.append(np.repeat(ids[s:s + 1000], CONTENT_TOP))
        B.append(ids[top].ravel())
        W.append(np.take_along_axis(S, top, 1).ravel())
    A, B, W = np.concatenate(A), np.concatenate(B), np.concatenate(W)
    keep = W > 0
    result = csr_top(A[keep], B[keep], W[keep], ids.max(), CONTENT_TOP)
    pd.to_pickle(result, path)
    return result


def baue_artefakte(bis, kaeufe, kunden, produkte):
    """Alle Kandidatenquellen aus der Historie vor `bis` (kein Blick in die Zukunft)."""
    path = cache(f"artefakte_{bis:%Y%m%d}.pkl")
    if os.path.exists(path):
        return pd.read_pickle(path)
    print(f"Baue Artefakte bis {bis:%d.%m.%Y} ...")
    n_items = produkte.index.max()
    sub_codes = {k: i for i, k in enumerate(sorted(produkte["key"].unique()))}
    prod_sub = np.full(n_items + 1, -1)
    prod_sub[produkte.index] = produkte["key"].map(sub_codes)

    h = kaeufe[(kaeufe["Date"] < bis).to_numpy()]
    sales = h[(h["Transaction Type"] == "Sale").to_numpy()]
    cust, prod = sales["Customer ID"].to_numpy(), sales["Product ID"].to_numpy()

    # Warenkorb = Kunde + Zeitstempel; Unterkategorien je Warenkorb
    inv = pd.DataFrame({"c": cust, "d": sales["Date"].to_numpy(), "s": prod_sub[prod]}).drop_duplicates()
    inv["i"] = inv.groupby(["c", "d"]).ngroup()
    n_baskets = inv["i"].nunique()

    # Assoziationsregeln auf Unterkategorie-Ebene (Apriori mit 2er-Itemsets; bei 26 Items alle häufig)
    sup = inv.groupby("s").size()
    pair = inv.merge(inv, on="i")
    pair = pair[pair["s_x"] != pair["s_y"]].groupby(["s_x", "s_y"]).size()
    n_sub = len(sub_codes)
    conf = np.zeros((n_sub, n_sub))
    lift = np.ones((n_sub, n_sub))
    for (a, b), c in pair.items():
        conf[a, b] = c / sup[a]
        lift[a, b] = conf[a, b] / (sup[b] / n_baskets)

    # Sequenz: Markov-Kette Unterkategorie im Kauf t -> Unterkategorie im Kauf t+1
    inv["r"] = inv.groupby("c")["d"].rank(method="dense").astype(int)
    nxt = inv[["c", "r", "s"]].merge(inv[["c", "r", "s"]].assign(r=lambda x: x["r"] - 1), on=["c", "r"])
    trans = np.zeros((n_sub, n_sub))
    np.add.at(trans, (nxt["s_x"].to_numpy(), nxt["s_y"].to_numpy()), 1)
    markov = trans / np.maximum(trans.sum(1, keepdims=True), 1)
    firsts = inv.drop_duplicates(["c", "d"]).sort_values(["c", "d"])
    gaps = firsts.groupby("c")["d"].diff().dt.days.dropna()

    # Popularität der letzten 90 Tage und Retourenquote bis zum Stichtag
    recent = sales[(sales["Date"] >= bis - pd.Timedelta(days=POP_TAGE)).to_numpy()]
    pop = np.bincount(recent["Product ID"], minlength=n_items + 1).astype(float)
    n_sales = np.bincount(prod, minlength=n_items + 1)
    n_ret = np.bincount(h.loc[(h["Transaction Type"] == "Return").to_numpy(), "Product ID"], minlength=n_items + 1)
    ret = n_ret / np.maximum(n_sales, 1)

    # Segment-Modell (Naive Bayes aus klassifikation.py): Geschlecht, Altersgruppe beim Kauf, Land
    k = kunden.reindex(cust)
    seg = pd.DataFrame({"Product ID": prod, "Gender": k["Gender"].to_numpy(), "Country": k["Country"].to_numpy(),
                        "Altersgruppe": altersgruppe((sales["Date"].to_numpy() - k["Date Of Birth"].to_numpy())
                                                     .astype("timedelta64[D]").astype(int) // 365.25)})
    nb = trainiere(seg).reindex(range(n_items + 1)).fillna(0)

    art = {
        "bis": bis, "sub_codes": sub_codes, "prod_sub": prod_sub,
        "sub_conf": conf, "sub_lift": lift, "sub_support": (sup / n_baskets).reindex(range(n_sub)).fillna(0).to_numpy(),
        "markov": markov, "gap_median": float(gaps.median()),
        "cf": item_cf(cust, prod, n_items), "pop": pop, "ret": ret, "nb": nb,
    }
    pd.to_pickle(art, path)
    return art


# ---------------------------------------------------------------- Ranking-Modell

class Ranker:
    """Logistische Regression (Newton-Verfahren, L2) auf standardisierten Merkmalen."""

    def __init__(self, gewichte=None):
        self.g = gewichte

    def fit(self, X, y, l2=1.0, iterationen=15):
        mean, std = X.mean(0), X.std(0) + 1e-9
        Z = np.hstack([(X - mean) / std, np.ones((len(X), 1))])
        w = np.zeros(Z.shape[1])
        for _ in range(iterationen):
            p = 1 / (1 + np.exp(-Z @ w))
            grad = Z.T @ (p - y) + l2 * np.r_[w[:-1], 0]
            H = (Z * (p * (1 - p))[:, None]).T @ Z + l2 * np.diag(np.r_[np.ones(len(w) - 1), 0])
            w -= np.linalg.solve(H, grad)
        self.g = {"mean": mean.tolist(), "std": std.tolist(), "w": w[:-1].tolist(), "b": float(w[-1]),
                  "features": FEATURES}
        return self

    def score(self, X):
        g = self.g
        return 1 / (1 + np.exp(-(((X - g["mean"]) / g["std"]) @ g["w"] + g["b"])))

    def speichern(self, path):
        json.dump(self.g, open(path, "w"), indent=2)

    @classmethod
    def laden(cls, path):
        return cls(json.load(open(path)))


# ---------------------------------------------------------------- Engine

class Engine:
    def __init__(self, bis=None, kaeufe=None, kunden=None, ranker="datei", datum=None):
        self.kaeufe = lade_kaeufe() if kaeufe is None else kaeufe
        self.kunden = lade_kunden() if kunden is None else kunden
        self.produkte = lade_produkte()
        bis = bis or self.kaeufe["Date"].max().normalize() + pd.Timedelta(days=1)
        self.bis = bis
        self.art = baue_artefakte(bis, self.kaeufe, self.kunden, self.produkte)
        self.content = content_aehnlichkeit(self.produkte)
        path = cache("ranker.json")
        if ranker == "datei":
            ranker = Ranker.laden(path) if os.path.exists(path) else None
        self.ranker = ranker

        p = self.produkte
        self.N = p.index.max() + 1
        dense = lambda s, fill=0: np.r_[fill, s.reindex(range(1, self.N)).to_numpy()]
        self.price = dense(p["price"], 1.0).astype(float)
        self.marge = dense((p["price"] - p["cost"]) / p["price"]).astype(float)
        self.cat_codes = {c: i for i, c in enumerate(sorted(p["cat"].unique()))}
        self.prod_cat = dense(p["cat"].map(self.cat_codes), -1).astype(int)
        self.prod_sub = self.art["prod_sub"]
        self.n_sub = len(self.art["sub_codes"])
        self.sub_names = {i: k for k, i in self.art["sub_codes"].items()}
        self.pop = self.art["pop"]
        self.ret = self.art["ret"]
        self.ret_max = np.quantile(self.ret[1:], RETOUREN_QUANTIL)
        self.rabatt = np.r_[0, rabatte_am(datum or bis, p, lade_rabatte())]
        self.size_has = {}
        for pid, sizes in p["sizes"].items():
            for s in sizes:
                self.size_has.setdefault(s, np.zeros(self.N, bool))[pid] = True

        # Historien: Verkäufe vor dem Stichtag, nach Kunde sortiert für schnelle Abfragen
        k = self.kaeufe
        sales = k[((k["Transaction Type"] == "Sale") & (k["Date"] < bis)).to_numpy()].sort_values(["Customer ID", "Date"])
        self.h_cust = sales["Customer ID"].to_numpy()
        self.h_prod = sales["Product ID"].to_numpy()
        self.h_date = sales["Date"].to_numpy()
        self.h_size = sales["Size"].astype(str).to_numpy()

        nb = self.art["nb"]
        self.nb_n = nb["n"].to_numpy()
        self.nb_cols = {c: nb[c].to_numpy() for c in nb.columns if "=" in c}
        self.nb_k = {f: sum(c.startswith(f + "=") for c in nb.columns) for f in ["Gender", "Altersgruppe", "Country"]}
        self.nb_prior = (self.nb_n + 1) / (self.nb_n + 1)[1:].sum()
        self.nb_prior[0] = 0

    # ---------- Kontext

    def historie(self, customer_id):
        lo, hi = np.searchsorted(self.h_cust, [customer_id, customer_id + 1])
        return self.h_prod[lo:hi], self.h_date[lo:hi], self.h_size[lo:hi]

    def kontext(self, customer_id=None, items=None, extra=None, segment=None):
        """Kontext für Merkmale: Historie des Kunden und/oder Session-Artikel (Produktseite, Warenkorb).
        extra: zusätzliche Käufe aus dem Web-Shop [(product_id, size, timestamp)]."""
        ctx = {"customer": customer_id, "segment": segment or {}, "sizes": {}, "gekauft": set(),
               "items": [], "last": [], "tage_seit_kauf": None}
        if customer_id is not None:
            prod, date, size = self.historie(customer_id)
            if extra:
                prod = np.r_[prod, [e[0] for e in extra]]
                size = np.r_[size, [e[1] for e in extra]]
                date = np.r_[date, np.array([e[2] for e in extra], dtype="datetime64[ns]")]
                order = np.argsort(date, kind="stable")
                prod, date, size = prod[order], date[order], size[order]
            ctx["gekauft"] = set(prod.tolist())
            if len(prod):
                ctx["last"] = prod[date == date.max()].tolist()
                ctx["items"] = list(dict.fromkeys(prod[::-1].tolist()))[:30]
                ctx["tage_seit_kauf"] = int((np.datetime64(self.bis) - date.max()) / np.timedelta64(1, "D"))
                cats = self.prod_cat[prod]
                for c in np.unique(cats):
                    werte = pd.Series(size[cats == c]).dropna()
                    werte = werte[werte != "nan"]
                    if len(werte):  # häufigste Größe des Kunden in dieser Kategorie
                        ctx["sizes"][c] = werte.mode().iat[0]
            if customer_id in self.kunden.index:
                k = self.kunden.loc[customer_id]
                alter = (self.bis - k["Date Of Birth"]).days // 365.25
                ctx["segment"] = {"Gender": k["Gender"], "Country": k["Country"],
                                  "Altersgruppe": str(altersgruppe([alter])[0])}
                ctx["kunde"] = {"name": k["Name"], "alter": int(alter), **ctx["segment"]}
        if items:  # Session-Artikel ersetzen die Historie als Basis für CF, Regeln und Sequenz
            ctx["items"] = ctx["last"] = list(items)
            ctx["session"] = list(items)
        return ctx

    # ---------- Merkmale (dicht über alle Produkte)

    def nb_profil(self, segment):
        """P(Produkt | Segment) per Naive Bayes; fehlende Merkmale werden ausgelassen."""
        log_p = np.log(self.nb_prior + 1e-12)
        for f, v in segment.items():
            if v is None or f not in self.nb_k:
                continue
            col = self.nb_cols.get(f"{f}={v}", np.zeros(self.N))
            log_p = log_p + np.log((col + 1) / (self.nb_n + self.nb_k[f]))
        log_p[0] = -np.inf
        p = np.exp(log_p - log_p.max())
        return p / p.sum()

    def merkmale(self, ctx):
        items = np.array(ctx["items"], dtype=int)
        last = np.array(ctx["last"], dtype=int)
        F = {}
        indptr, nb, w = self.art["cf"]
        cf = np.zeros(self.N)
        for i in items:
            np.add.at(cf, nb[indptr[i]:indptr[i + 1]], w[indptr[i]:indptr[i + 1]])
        F["cf"] = np.log1p(cf * 100)
        indptr, nb, w = self.content
        ct = np.zeros(self.N)
        for i in items[:10]:
            np.maximum.at(ct, nb[indptr[i]:indptr[i + 1]], w[indptr[i]:indptr[i + 1]])
        F["content"] = ct
        subs = np.unique(self.prod_sub[items]) if len(items) else np.array([], int)
        sub_lift = np.log(self.art["sub_lift"][subs].max(0)) if len(subs) else np.zeros(self.n_sub)
        F["subregel"] = sub_lift[self.prod_sub].clip(0)
        last_subs = np.unique(self.prod_sub[last]) if len(last) else np.array([], int)
        seq = self.art["markov"][last_subs].mean(0) if len(last_subs) else np.zeros(self.n_sub)
        F["sequenz"] = seq[self.prod_sub]
        if ctx["segment"]:
            p = self.nb_profil(ctx["segment"])
            F["profil"] = np.log(np.maximum(p, 1e-12) / np.maximum(self.nb_prior, 1e-12))
            F["profil"][0] = 0
            ctx["_segment_p"] = p
        else:
            F["profil"] = np.zeros(self.N)
        F["popularitaet"] = np.log1p(self.pop)
        F["preis"] = np.log(self.price)
        F["marge"] = self.marge
        F["rabatt"] = self.rabatt
        F["retouren"] = self.ret
        g = np.full(self.N, 0.5)
        for c, s in ctx["sizes"].items():
            has = self.size_has.get(s, np.zeros(self.N, bool))
            g[self.prod_cat == c] = has[self.prod_cat == c].astype(float)
        F["groesse"] = g
        basis = items if len(items) else np.array([], int)
        cat_share = np.bincount(self.prod_cat[basis], minlength=len(self.cat_codes)) / max(len(basis), 1)
        sub_share = np.bincount(self.prod_sub[basis], minlength=self.n_sub) / max(len(basis), 1)
        F["kategorie_anteil"] = cat_share[self.prod_cat]
        F["sub_anteil"] = sub_share[self.prod_sub]
        return F

    # ---------- 1. Kandidaten

    def kandidaten(self, F, ctx, platzierung):
        """Vereinigung der Top-Listen je Quelle; liefert Produkt-IDs und Quellen-Bitmaske."""
        quellen = np.zeros(self.N, dtype=np.int16)

        def top(score, n, bit):
            score = score.copy()
            score[0] = 0
            idx = np.argpartition(-score, n)[:n]
            idx = idx[score[idx] > 0]
            quellen[idx] |= 1 << bit

        pop = self.pop + 1
        top(F["cf"], 100, 0)
        top(np.expm1(F["subregel"]) * pop, 60, 1)
        top(F["sequenz"] * pop, 40, 2)
        top(F["content"], 40, 3)
        if platzierung in ("home", "email"):
            top(ctx.get("_segment_p", self.nb_prior), 80, 4)
            top(pop, 50, 5)
            top(self.rabatt * pop, 30, 6)
        else:
            cats = np.unique(self.prod_cat[np.array(ctx["items"], int)])
            top(pop * np.isin(self.prod_cat, cats), 40, 5)
        ids = np.flatnonzero(quellen)
        return ids, quellen[ids]

    # ---------- 2. Ranking und 3. Geschäftsregeln

    def empfehlen(self, ctx, platzierung="home", n=8, budget=None, subs=None):
        """Komplette Pipeline. Liefert alle Kandidaten mit Merkmalen, Score und Status."""
        F = self.merkmale(ctx)
        ids, quellen = self.kandidaten(F, ctx, platzierung)
        if subs is not None:
            keep = np.isin(self.prod_sub[ids], list(subs))
            ids, quellen = ids[keep], quellen[keep]
        X = np.column_stack([F[f][ids] for f in FEATURES])
        score = self.ranker.score(X) if self.ranker else X[:, FEATURES.index("cf")] + X[:, FEATURES.index("popularitaet")]
        df = pd.DataFrame(X, columns=FEATURES, index=ids)
        df["score"] = score
        df["quellen"] = [", ".join(q for b, q in enumerate(QUELLEN) if m >> b & 1) for m in quellen]

        status = pd.Series("ok", index=ids)
        session_subs = set(self.prod_sub[ctx.get("session", [])].tolist())
        status[np.isin(ids, list(ctx["gekauft"] | set(ctx.get("session", []))))] = "schon gekauft / im Warenkorb"
        if session_subs:
            status[(status == "ok") & np.isin(self.prod_sub[ids], list(session_subs))] = "Substitut (gleiche Unterkategorie)"
        status[(status == "ok") & (df["groesse"].to_numpy() == 0)] = "Größe nicht verfügbar"
        status[(status == "ok") & (self.ret[ids] > self.ret_max)] = "hohe Retourenquote"
        if budget is not None:
            status[(status == "ok") & (self.price[ids] > budget)] = "zu teuer für Gratis-Versand-Lücke"
        df["status"] = status
        df = df.sort_values("score", ascending=False)

        je_sub, gewaehlt = {}, 0
        for pid in df.index[df["status"] == "ok"]:
            s = self.prod_sub[pid]
            if je_sub.get(s, 0) >= MAX_PRO_SUB:
                df.at[pid, "status"] = "Vielfalt (max. 2 je Unterkategorie)"
            elif gewaehlt < n:
                je_sub[s] = je_sub.get(s, 0) + 1
                gewaehlt += 1
                df.at[pid, "status"] = "empfohlen"
            else:
                df.at[pid, "status"] = "Reserve"
        df["rang"] = np.where(df["status"] == "empfohlen", (df["status"] == "empfohlen").cumsum(), 0)
        return df

    def top(self, df):
        return df.index[df["status"] == "empfohlen"].tolist()

    # ---------- Platzierungen

    def fuer_produkt(self, product_id, customer_id=None, n=4, extra=None):
        ctx = self.kontext(customer_id, items=[product_id], extra=extra)
        return self.empfehlen(ctx, "produkt", n)

    def fuer_warenkorb(self, items, customer_id=None, n=4, extra=None):
        ctx = self.kontext(customer_id, items=items, extra=extra)
        return self.empfehlen(ctx, "warenkorb", n)

    def addons(self, items, budget, customer_id=None, n=4, extra=None):
        ctx = self.kontext(customer_id, items=items, extra=extra)
        return self.empfehlen(ctx, "warenkorb", n, budget=budget)

    def fuer_kunde(self, customer_id, n=12, extra=None):
        return self.empfehlen(self.kontext(customer_id, extra=extra), "home", n)

    def fuer_segment(self, segment, n=12):
        p = self.nb_profil({k: v for k, v in segment.items() if v})
        p[self.ret > self.ret_max] = 0
        return np.argsort(-p)[:n].tolist(), p

    def bestseller(self, n=12, ausser=(), budget=None, kategorien=None, ohne_subs=()):
        score = self.pop.copy()
        score[0] = 0
        score[list(ausser)] = 0
        score[self.ret > self.ret_max] = 0
        if budget is not None:
            score[self.price > budget] = 0
        if kategorien is not None:
            score[~np.isin(self.prod_cat, list(kategorien))] = 0
        if ohne_subs:
            score[np.isin(self.prod_sub, list(ohne_subs))] = 0
        return [int(i) for i in np.argsort(-score)[:n] if score[i] > 0]

    def follow_up_email(self, customer_id, extra=None, n=4):
        """Sequenzmodell: wahrscheinlichste nächste Unterkategorien nach dem letzten Kauf."""
        ctx = self.kontext(customer_id, extra=extra)
        if not ctx["last"]:
            return None
        last_subs = np.unique(self.prod_sub[ctx["last"]])
        p_next = self.art["markov"][last_subs].mean(0)
        next_subs = np.argsort(-p_next)[:3]
        df = self.empfehlen(ctx, "email", n, subs=next_subs)
        letzter = self.bis - pd.Timedelta(days=ctx["tage_seit_kauf"] or 0)
        tage = int(np.clip(self.art["gap_median"] / 2, 14, 28))
        return {"versand": letzter + pd.Timedelta(days=tage), "tage_nach_kauf": tage,
                "naechste_subs": [(self.sub_names[s], float(p_next[s])) for s in next_subs],
                "produkte": self.top(df), "tabelle": df}

    # ---------- Ausgabe für die Website

    def web_produkte(self, ids):
        p = self.produkte.loc[[int(i) for i in ids]]
        return [{"id": int(i), "cat": r.cat, "sub": r.sub, "name": r.name, "de": r.de,
                 "color": r.color if isinstance(r.color, str) else None,
                 "sizes": r.sizes, "price": float(r.price), "sold": int(r.sold), "ret": float(r.ret)}
                for i, r in zip(p.index, p.itertuples())]


# ---------------------------------------------------------------- Training und Evaluation

def labels(kaeufe, ab):
    w = kaeufe[((kaeufe["Transaction Type"] == "Sale") & (kaeufe["Date"] >= ab)
                & (kaeufe["Date"] < ab + pd.Timedelta(days=LABEL_TAGE))).to_numpy()]
    return w.groupby("Customer ID")["Product ID"].agg(set)


def stichprobe(engine, kaeufe, n, seed):
    """Kunden mit Historie vor dem Stichtag und mindestens einem Kauf im Label-Fenster."""
    y = labels(kaeufe, engine.bis)
    y = y[y.index.isin(np.unique(engine.h_cust))]
    return y.sample(min(n, len(y)), random_state=seed)


def trainiere_ranker(kaeufe, kunden, n_kunden=8000):
    engine = Engine(TRAIN_CUTOFF, kaeufe, kunden, ranker=None)
    Xs, ys, treffer, gesamt = [], [], 0, 0
    for cid, gekauft in stichprobe(engine, kaeufe, n_kunden, 1).items():
        ctx = engine.kontext(cid)
        F = engine.merkmale(ctx)
        ids, _ = engine.kandidaten(F, ctx, "home")
        ids = ids[~np.isin(ids, list(ctx["gekauft"]))]
        y = np.isin(ids, list(gekauft))
        treffer += y.sum()
        gesamt += len(gekauft)
        Xs.append(np.column_stack([F[f][ids] for f in FEATURES]))
        ys.append(y)
    X, y = np.vstack(Xs), np.concatenate(ys).astype(float)
    print(f"Training: {len(X):,} Kandidaten, {int(y.sum())} Positive, Kandidaten-Recall {treffer / gesamt:.2%}")
    ranker = Ranker().fit(X, y)
    ranker.speichern(cache("ranker.json"))
    return ranker


def evaluiere(kaeufe, kunden, ranker, n_kunden=5000, k=10):
    """Offline-Evaluation auf 2025: Recall@k, NDCG@k, Hit-Rate, Abdeckung, Vielfalt."""
    engine = Engine(TEST_CUTOFF, kaeufe, kunden, ranker=ranker)
    strategien = {"Bestseller (Baseline)": [], "Segment (Naive Bayes)": [], "Item-CF": [],
                  "Engine (Kandidaten + Ranking + Regeln)": []}
    kand_treffer = kand_gesamt = 0
    for cid, gekauft in stichprobe(engine, kaeufe, n_kunden, 2).items():
        ctx = engine.kontext(cid)
        gek = list(ctx["gekauft"])
        df = engine.empfehlen(ctx, "home", k)
        kand_treffer += len(gekauft & set(df.index))
        kand_gesamt += len(gekauft)
        F_cf = engine.merkmale(ctx)["cf"]
        F_cf[gek] = 0
        F_cf[0] = 0
        cf = [int(i) for i in np.argsort(-F_cf)[:k] if F_cf[i] > 0]
        cf += engine.bestseller(k, ausser=gek + cf)[:k - len(cf)]
        seg = ctx["_segment_p"].copy()
        seg[gek] = 0
        listen = {"Bestseller (Baseline)": engine.bestseller(k, ausser=gek),
                  "Segment (Naive Bayes)": np.argsort(-seg)[:k].tolist(),
                  "Item-CF": cf,
                  "Engine (Kandidaten + Ranking + Regeln)": engine.top(df)}
        for name, recs in listen.items():
            hits = [r in gekauft for r in recs]
            dcg = sum(1 / np.log2(i + 2) for i, h in enumerate(hits) if h)
            idcg = sum(1 / np.log2(i + 2) for i in range(min(len(gekauft), k)))
            strategien[name].append((any(hits), sum(hits) / len(gekauft), dcg / idcg, recs,
                                     len(set(engine.prod_sub[recs].tolist()))))
    ergebnis = []
    for name, rows in strategien.items():
        ergebnis.append({"Strategie": name,
                         f"Hit-Rate@{k}": float(np.mean([r[0] for r in rows])),
                         f"Recall@{k}": float(np.mean([r[1] for r in rows])),
                         f"NDCG@{k}": float(np.mean([r[2] for r in rows])),
                         "Abdeckung": len({p for r in rows for p in r[3]}) / (engine.N - 1),
                         "Vielfalt (Unterkat. in Top 10)": float(np.mean([r[4] for r in rows]))})
    out = {"stichtag_training": f"{TRAIN_CUTOFF:%d.%m.%Y}", "stichtag_test": f"{TEST_CUTOFF:%d.%m.%Y}",
           "label_tage": LABEL_TAGE, "kunden": len(strategien["Item-CF"]), "k": k,
           "kandidaten_recall": kand_treffer / kand_gesamt, "ergebnis": ergebnis}
    json.dump(out, open(cache("evaluation.json"), "w"), indent=2, ensure_ascii=False)
    return out


def lade_evaluation():
    path = cache("evaluation.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


if __name__ == "__main__":
    kaeufe, kunden = lade_kaeufe(), lade_kunden()
    lade_produkte()
    ranker = trainiere_ranker(kaeufe, kunden)
    for f, w in sorted(zip(FEATURES, ranker.g["w"]), key=lambda x: -abs(x[1])):
        print(f"  {f:18s} {w:+.3f}")
    ev = evaluiere(kaeufe, kunden, ranker)
    print(f"Kandidaten-Recall Test: {ev['kandidaten_recall']:.2%}")
    print(pd.DataFrame(ev["ergebnis"]).to_string(index=False))
    Engine(kaeufe=kaeufe, kunden=kunden)  # Produktiv-Artefakte (alle Daten) vorbauen
