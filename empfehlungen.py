"""Profitorientierte Cross-Selling-Engine nach Projektplan und KI-Business-Canvas (Artefakt 1).

1. Kandidaten aus mehreren Quellen (Unterkategorie-Regeln, Item-to-Item-CF über Kundenhistorien,
   Markov-Kette der Unterkategorien, Content-Ähnlichkeit, Segment-Bestseller, Kampagnen,
   Kinder-Regel, Push-Liste des Category Managements)
2. Relevanz = Kaufwahrscheinlichkeit aus einer logistischen Regression (numpy)
3. Retourenwahrscheinlichkeit je Artikel aus einer zweiten logistischen Regression
   (Klassengewichtung, anschließend Platt-Kalibrierung)
4. Score = Relevanz × (1 − Retourenwahrscheinlichkeit) × Deckungsbeitrag^λ
   λ = 0: reine Relevanz, λ = 1: erwarteter Deckungsbeitrag. Warenkörbe mit negativem DB → λ maximal.
5. Feste Regeln, die das Modell nicht übersteuern kann (schon gekauft, Sperrliste, Größe),
   dazu Komplemente statt Substitute, nur positiver DB, Vielfalt
6. Offline-Evaluation mit Zeit-Split gegen Top-Seller- und Apriori-Baseline, Top 5

Annahme: unbegrenzter Bestand, Lieferfenster werden nicht betrachtet.
Einmalig bauen und evaluieren:  python empfehlungen.py
"""
import json
import os
import re
import sys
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
TOPSELLER_TAGE = 30           # Baseline: Top-Seller nach Absatz der letzten 30 Tage
MAX_PRO_SUB = 2               # Vielfalt: höchstens 2 Empfehlungen je Unterkategorie
TOP_N = 5                     # Output je Warenkorb bzw. Produktseite
GRATIS_VERSAND = 75.0         # Versandkostenfrei ab diesem Warenkorbwert (USD)

# Profitgewichtung: vom Category Management gesetzt, nach oben begrenzt und offengelegt
LAMBDA_STANDARD = 0.25  # bester Kompromiss in der Trade-off-Kurve der Offline-Evaluation
LAMBDA_MAX = 1.0
LAMBDAS = [0.0, 0.25, 0.5, 0.75, 1.0]  # für die Trade-off-Kurve
PUSH_PLAETZE = 1                        # so viele Plätze je Liste dürfen Push-Artikel belegen

# Merkmale der Relevanz (Kaufwahrscheinlichkeit). Marge und Retouren stecken direkt im Score.
FEATURES = ["cf", "subregel", "sequenz", "content", "profil", "popularitaet", "preis",
            "rabatt", "groesse", "kategorie_anteil", "sub_anteil"]
QUELLEN = ["CF", "Sub-Regel", "Sequenz", "Content", "Segment", "Bestseller", "Kampagne", "Kinder", "Push"]
HARTE_REGELN = ("schon gekauft / im Warenkorb", "Sperrliste", "Größe nicht verfügbar")
DB_KLASSEN = ("niedrig", "mittel", "hoch")

# Begründungen (intern Deutsch, auf der Website Englisch); Kunden sehen keine wirtschaftlichen Details
ERKLAERBAR = ["cf", "subregel", "sequenz", "content", "profil", "popularitaet", "rabatt"]
GRUENDE = {
    "cf": ("Kunden mit ähnlichen Käufen kauften auch", "Customers with similar purchases also bought this"),
    "subregel": ("Oft zusammen gekauft mit {sub}", "Often bought with {sub}"),
    "sequenz": ("Wird oft als Nächstes gekauft", "Often bought next"),
    "content": ("Ähnlicher Stil", "Similar in style"),
    "profil": ("Beliebt bei ähnlichen Kunden", "Popular with customers like you"),
    "popularitaet": ("Aktueller Bestseller", "Bestseller right now"),
    "rabatt": ("Gerade im Sale", "On sale right now"),
    "kinder": ("Kinderartikel gekauft → Kinderkleidung", "Because you've shopped for kids"),
    "push": ("Push-Liste (Category Management)", "Featured pick"),
}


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

def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -35, 35)))


def logit_fit(X, y, gewicht=None, l2=1.0, iterationen=15):
    """Logistische Regression (Newton-Verfahren, L2) auf standardisierten Merkmalen, optional gewichtet."""
    mean, std = X.mean(0), X.std(0) + 1e-9
    Z = np.hstack([(X - mean) / std, np.ones((len(X), 1))])
    s = np.ones(len(X)) if gewicht is None else gewicht
    w = np.zeros(Z.shape[1])
    reg = np.r_[np.ones(len(w) - 1), 0]
    for _ in range(iterationen):
        p = sigmoid(Z @ w)
        grad = Z.T @ (s * (p - y)) + l2 * reg * w
        H = (Z * (s * p * (1 - p))[:, None]).T @ Z + l2 * np.diag(reg)
        w -= np.linalg.solve(H, grad)
    return {"mean": mean.tolist(), "std": std.tolist(), "w": w[:-1].tolist(), "b": float(w[-1])}


def logit(g, X):
    return ((X - g["mean"]) / g["std"]) @ g["w"] + g["b"]


class Ranker:
    """Relevanz: Wahrscheinlichkeit, dass der Kunde den Kandidaten in den nächsten 30 Tagen kauft."""

    def __init__(self, gewichte=None):
        self.g = gewichte

    def fit(self, X, y):
        self.g = {**logit_fit(X, y), "features": FEATURES}
        return self

    def score(self, X):
        return sigmoid(logit(self.g, X))

    def speichern(self, path):
        json.dump(self.g, open(path, "w"), indent=2)

    @classmethod
    def laden(cls, path):
        g = json.load(open(path))
        return cls(g) if g.get("features") == FEATURES else None  # altes Modell mit anderen Merkmalen


class RetourenModell:
    """Retourenwahrscheinlichkeit je Artikel: logistische Regression auf Unterkategorie, Preis und Rabatt.
    Retouren sind selten (≈ 5 %), deshalb Klassengewichtung im Training und Platt-Kalibrierung danach
    (King & Zeng 2001)."""

    def __init__(self, g=None):
        self.g = g

    def matrix(self, keys, preis, rabatt):
        onehot = (np.asarray(keys)[:, None] == np.array(self.g["keys"])[None, :]).astype(float)
        return np.column_stack([onehot, np.log(np.maximum(preis, 1)), rabatt])

    def fit(self, keys, preis, rabatt, y, seed=3):
        self.g = {"keys": sorted(set(keys))}
        X = self.matrix(keys, preis, rabatt)
        rng = np.random.default_rng(seed)
        kal = rng.random(len(y)) < 1 / 3  # ein Drittel nur für die Kalibrierung
        y_tr = y[~kal]
        gewicht = np.where(y_tr == 1, 0.5 / y_tr.mean(), 0.5 / (1 - y_tr.mean()))
        self.g.update(logit_fit(X[~kal], y_tr, gewicht))
        z = logit(self.g, X[kal])[:, None]
        platt = logit_fit(z, y[kal].astype(float), l2=1e-3)
        self.g["platt"] = platt
        p = self.wahrscheinlichkeit(X[kal])
        self.g["guete"] = {"zeilen": int(len(y)), "retourenquote": float(y.mean()),
                           "mittel_vorhersage": float(p.mean()), "min": float(p.min()), "max": float(p.max())}
        return self

    def wahrscheinlichkeit(self, X):
        z = logit(self.g, X)[:, None]
        return sigmoid(logit(self.g["platt"], z))

    def vorhersage(self, keys, preis, rabatt):
        return self.wahrscheinlichkeit(self.matrix(keys, preis, rabatt))

    def speichern(self, path):
        json.dump(self.g, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    @classmethod
    def laden(cls, path):
        return cls(json.load(open(path, encoding="utf-8"))) if os.path.exists(path) else None


def trainiere_retourenmodell(bis=TRAIN_CUTOFF, n=600_000):
    """Label: Verkaufszeile, zu der derselbe Kunde dasselbe Produkt in derselben Größe später zurückgab."""
    produkte = lade_produkte()
    t = pd.read_csv(os.path.join(DATA, "transactions.csv"),
                    usecols=["Customer ID", "Product ID", "Size", "Unit Price", "Currency", "Discount",
                             "Date", "Transaction Type"], parse_dates=["Date"])
    t = t[t["Date"] < bis]
    key = ["Customer ID", "Product ID", "Size"]
    sales = t[t["Transaction Type"] == "Sale"].reset_index(drop=True)
    rets = t.loc[t["Transaction Type"] == "Return", key + ["Date"]].rename(columns={"Date": "Rueckgabe"})
    m = sales.reset_index().merge(rets, on=key)
    y = np.zeros(len(sales))
    y[m.loc[m["Rueckgabe"] >= m["Date"].dt.normalize(), "index"].unique()] = 1
    idx = np.random.default_rng(5).choice(len(sales), min(n, len(sales)), replace=False)
    s = sales.iloc[idx]
    modell = RetourenModell().fit(produkte["key"].reindex(s["Product ID"]).to_numpy(),
                                  (s["Unit Price"] * s["Currency"].map(FX_USD)).to_numpy(),
                                  s["Discount"].to_numpy(), y[idx])
    modell.speichern(cache("retouren.json"))
    return modell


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
        self.cost = dense(p["cost"]).astype(float)
        self.cat_codes = {c: i for i, c in enumerate(sorted(p["cat"].unique()))}
        self.prod_cat = dense(p["cat"].map(self.cat_codes), -1).astype(int)
        self.prod_sub = self.art["prod_sub"]
        self.n_sub = len(self.art["sub_codes"])
        self.sub_names = {i: k for k, i in self.art["sub_codes"].items()}
        self.pop = self.art["pop"]
        self.ret = self.art["ret"]  # historische Retourenquote (nur zur Anzeige)
        self.rabatt = np.r_[0, rabatte_am(datum or bis, p, lade_rabatte())]

        # Deckungsbeitrag je Stück zum aktuellen Verkaufspreis (nach laufender Rabattaktion)
        self.db = self.price * (1 - self.rabatt) - self.cost
        self.db[0] = 0
        db_liste = (self.price - self.cost)[1:]
        self.db_grenzen = np.quantile(db_liste, [1 / 3, 2 / 3])  # Klassen niedrig / mittel / hoch
        self.db_ref = float(np.median(db_liste))

        # Retourenwahrscheinlichkeit je Produkt aus dem Retourenmodell (sonst historische Quote)
        modell = RetourenModell.laden(cache("retouren.json"))
        self.retourenmodell = modell
        self.p_ret = self.ret.astype(float).copy()
        if modell:
            keys = p["key"].reindex(range(1, self.N)).fillna("").to_numpy()
            self.p_ret[1:] = modell.vorhersage(keys, self.price[1:], self.rabatt[1:])

        # Steuerung durch das Category Management (λ, Sperr- und Push-Liste)
        self.lam, self.sperre, self.push = LAMBDA_STANDARD, set(), set()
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
        recent = self.h_date >= np.datetime64(bis - pd.Timedelta(days=TOPSELLER_TAGE))
        self.pop30 = np.bincount(self.h_prod[recent], minlength=self.N).astype(float)
        self.kinder_code = self.cat_codes.get("Children")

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
               "items": [], "last": [], "tage_seit_kauf": None, "kinder": False}
        if customer_id is not None:
            prod, date, size = self.historie(customer_id)
            if extra:
                prod = np.r_[prod, [e[0] for e in extra]]
                size = np.r_[size, [e[1] for e in extra]]
                date = np.r_[date, np.array([e[2] for e in extra], dtype="datetime64[ns]")]
                order = np.argsort(date, kind="stable")
                prod, date, size = prod[order], date[order], size[order]
            ctx["gekauft"] = set(prod.tolist())
            # Regel aus dem Projektplan: wer Kinderartikel gekauft hat, bekommt Kinderkleidung als Kandidaten
            ctx["kinder"] = bool(len(prod)) and bool((self.prod_cat[prod.astype(int)] == self.kinder_code).any())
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

    def groessen(self, ctx):
        """1 = übliche Größe des Kunden verfügbar, 0 = nicht verfügbar, 0.5 = Größe unbekannt."""
        g = np.full(self.N, 0.5)
        for c, s in ctx["sizes"].items():
            has = self.size_has.get(s, np.zeros(self.N, bool))
            g[self.prod_cat == c] = has[self.prod_cat == c].astype(float)
        return g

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
        if len(subs):
            lifts = self.art["sub_lift"][subs]
            sub_lift = np.log(lifts.max(0))
            ctx["_regel_von"] = subs[lifts.argmax(0)]  # aus welcher Unterkategorie die stärkste Regel kommt
        else:
            sub_lift = np.zeros(self.n_sub)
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
        F["rabatt"] = self.rabatt
        F["groesse"] = self.groessen(ctx)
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
        if ctx.get("kinder"):
            top(pop * (self.prod_cat == self.kinder_code), 40, 7)
        push = [i for i in self.push if 0 < i < self.N]
        quellen[push] |= 1 << 8
        ids = np.flatnonzero(quellen)
        return ids, quellen[ids]

    # ---------- 2. Relevanz, Wirtschaftlichkeit, Begründung

    def relevanz(self, X):
        if self.ranker:
            return self.ranker.score(X)
        r = X[:, FEATURES.index("cf")] + X[:, FEATURES.index("popularitaet")]  # nur vor dem ersten Training
        return r / max(r.max(), 1e-9) * 0.01

    def wirtschaft(self, df):
        """Retourenwahrscheinlichkeit, Deckungsbeitrag, DB-Klasse und erwarteter DB je Zeile."""
        ids = df.index.to_numpy()
        df["p_retoure"] = self.p_ret[ids]
        df["db"] = self.db[ids]
        df["db_klasse"] = np.array(DB_KLASSEN)[np.digitize(self.db[ids], self.db_grenzen)]
        df["erw_db"] = df["relevanz"] * (1 - df["p_retoure"]) * df["db"]
        return df

    def kennzahlen(self, ctx, ids, F=None):
        """Relevanz und Wirtschaftlichkeit für eine beliebige Liste (z. B. die Baselines)."""
        ids = np.asarray(ids, dtype=int)
        F = self.merkmale(ctx) if F is None else F
        df = pd.DataFrame(index=ids)
        df["relevanz"] = self.relevanz(np.column_stack([F[f][ids] for f in FEATURES]))
        return self.wirtschaft(df)

    def begruendung(self, X, quellen, ids, ctx):
        """Begründung je Empfehlung: das Merkmal, das den Kandidaten am stärksten von den anderen abhebt
        (Gewicht × Abstand zum Median der Kandidaten). Popularität dominiert das Modell fast überall und
        wird deshalb nur genannt, wenn kein spezifischeres Signal positiv beiträgt. Push- und Kinder-Regel
        haben Vorrang."""
        if not len(ids):
            return [], []
        if self.ranker:
            g = self.ranker.g
            spalten = [FEATURES.index(f) for f in ERKLAERBAR]
            Z = ((X - g["mean"]) / g["std"])[:, spalten]
            beitrag = (Z - np.median(Z, 0)) * np.array(g["w"])[spalten]
            beitrag[:, ERKLAERBAR.index("popularitaet")] = -np.inf
            best = np.array(ERKLAERBAR, dtype=object)[beitrag.argmax(1)]
            best[beitrag.max(1) <= 0] = "popularitaet"
        else:
            best = np.full(len(ids), "popularitaet", dtype=object)
        regel_von = ctx.get("_regel_von")
        de, en = [], []
        for pid, b, q in zip(ids, best, quellen):
            if q >> 8 & 1:
                b = "push"
            elif q >> 7 & 1 and self.prod_cat[pid] == self.kinder_code:
                b = "kinder"
            elif b == "subregel" and regel_von is None:
                b = "popularitaet"
            t_de, t_en = GRUENDE[b]
            if b == "subregel":
                sub = self.sub_names[regel_von[self.prod_sub[pid]]].split(" · ")[-1]
                t_de, t_en = t_de.format(sub=sub), t_en.format(sub=sub.lower())
            de.append(t_de)
            en.append(t_en)
        return de, en

    # ---------- 3. Regeln

    def erlaubt(self, ctx, groesse=None):
        """Feste Regeln als Maske über alle Produkte; gelten für KI und Baselines gleichermaßen."""
        ok = np.ones(self.N, bool)
        ok[0] = False
        ok[list(ctx["gekauft"] | set(ctx.get("session", [])))] = False
        ok[[i for i in self.sperre if 0 < i < self.N]] = False
        ok &= (self.groessen(ctx) if groesse is None else groesse) != 0
        return ok

    def verstoesse(self, ctx, ids):
        return int((~self.erlaubt(ctx)[np.asarray(ids, dtype=int)]).sum()) if len(ids) else 0

    def regeln(self, ctx, ids, groesse):
        status = np.full(len(ids), "ok", dtype=object)

        def setze(maske, text):
            status[(status == "ok") & maske] = text

        session = ctx.get("session") or []
        setze(np.isin(ids, list(ctx["gekauft"] | set(session))), HARTE_REGELN[0])
        setze(np.isin(ids, list(self.sperre)), HARTE_REGELN[1])
        setze(groesse == 0, HARTE_REGELN[2])
        if session:
            setze(np.isin(self.prod_sub[ids], self.prod_sub[session]), "Substitut (gleiche Unterkategorie)")
        setze(self.db[ids] <= 0, "negativer Deckungsbeitrag")
        return status

    def lambda_fuer(self, ctx):
        """λ des Category Managements; Warenkörbe mit negativem DB bekommen die maximale Profitgewichtung."""
        session = ctx.get("session") or []
        korb_db = float(self.db[session].sum()) if session else None
        if korb_db is not None and korb_db < 0:
            return LAMBDA_MAX, korb_db
        return min(max(self.lam, 0.0), LAMBDA_MAX), korb_db

    def steuerung(self, lam=None, sperre=None, push=None):
        if lam is not None:
            self.lam = min(max(float(lam), 0.0), LAMBDA_MAX)
        if sperre is not None:
            self.sperre = set(sperre)
        if push is not None:
            self.push = set(push)

    # ---------- Pipeline

    def bewerten(self, ctx, platzierung="home", subs=None, F=None):
        """Kandidaten mit Relevanz, Retourenwahrscheinlichkeit, DB, Begründung und Regelstatus."""
        F = self.merkmale(ctx) if F is None else F
        ids, quellen = self.kandidaten(F, ctx, platzierung)
        if subs is not None:
            keep = np.isin(self.prod_sub[ids], list(subs))
            ids, quellen = ids[keep], quellen[keep]
        X = np.column_stack([F[f][ids] for f in FEATURES])
        df = pd.DataFrame(X, columns=FEATURES, index=ids)
        df["relevanz"] = self.relevanz(X)
        self.wirtschaft(df)
        df["quellen"] = [", ".join(q for b, q in enumerate(QUELLEN) if m >> b & 1) for m in quellen]
        df["grund_de"], df["grund_en"] = self.begruendung(X, quellen, ids, ctx)
        df["push"] = (quellen >> 8 & 1).astype(bool)
        df["status"] = self.regeln(ctx, ids, F["groesse"][ids])
        return df

    def auswaehlen(self, df, n, lam):
        """Score = Relevanz × (1 − P(Retoure)) × (DB / Median-DB)^λ, dann Vielfalt und Top n.
        Push-Artikel, die alle Regeln erfüllen, bekommen höchstens PUSH_PLAETZE der n Plätze."""
        df = df.copy()
        faktor = (np.maximum(df["db"].to_numpy(), 0.01) / self.db_ref) ** lam
        df["score"] = df["relevanz"] * (1 - df["p_retoure"]) * faktor
        df = df.sort_values("score", ascending=False)
        status = df["status"].to_numpy().copy()
        subs = self.prod_sub[df.index.to_numpy()]
        je_sub, gewaehlt = {}, 0
        for i in np.flatnonzero(status == "ok"):
            if gewaehlt >= n:
                break
            if je_sub.get(subs[i], 0) >= MAX_PRO_SUB:
                status[i] = "Vielfalt (max. 2 je Unterkategorie)"
            else:
                je_sub[subs[i]] = je_sub.get(subs[i], 0) + 1
                gewaehlt += 1
                status[i] = "empfohlen"
        status[status == "ok"] = "Reserve"
        push = df["push"].to_numpy()
        offen = max(PUSH_PLAETZE - int((push & (status == "empfohlen")).sum()), 0)
        for i in np.flatnonzero(push & (status == "Reserve"))[:offen]:
            gewaehlt = np.flatnonzero((status == "empfohlen") & ~push)
            if not len(gewaehlt):
                break
            status[gewaehlt[-1]] = "Reserve (Platz für Push-Artikel)"
            status[i] = "empfohlen"
        df["status"] = status
        df["rang"] = np.where(status == "empfohlen", np.cumsum(status == "empfohlen"), 0)
        return df

    def empfehlen(self, ctx, platzierung="home", n=8, subs=None, lam=None):
        """Komplette Pipeline. Liefert alle Kandidaten mit Merkmalen, Score, Begründung und Status."""
        df = self.bewerten(ctx, platzierung, subs)
        lam_eff, korb_db = self.lambda_fuer(ctx)
        if lam is not None:
            lam_eff = lam
        df = self.auswaehlen(df, n, lam_eff)
        df.attrs.update(lam=lam_eff, korb_db=korb_db, negativer_korb=korb_db is not None and korb_db < 0)
        return df

    def top(self, df):
        return df.index[df["status"] == "empfohlen"].tolist()

    # ---------- Baselines (gleiche feste Regeln wie die KI)

    def baseline_topseller(self, ctx, n=TOP_N):
        """Statische Top-Seller-Liste nach Absatz der letzten 30 Tage, für alle Warenkörbe gleich."""
        score = np.where(self.erlaubt(ctx), self.pop30, 0)
        return [int(i) for i in np.argsort(-score)[:n] if score[i] > 0]

    def baseline_apriori(self, ctx, n=TOP_N):
        """Apriori: Unterkategorien mit der höchsten Confidence zu den Artikeln im Kontext,
        je Unterkategorie der meistverkaufte Artikel."""
        items = np.array(ctx["items"], dtype=int)
        if not len(items):
            return self.baseline_topseller(ctx, n)
        subs = np.unique(self.prod_sub[items])
        conf = self.art["sub_conf"][subs].max(0)
        conf[subs] = 0
        score = np.where(self.erlaubt(ctx), self.pop30, 0)
        out = []
        for s in np.argsort(-conf):
            if len(out) >= n or conf[s] <= 0:
                break
            cand = np.flatnonzero((self.prod_sub == s) & (score > 0))
            if len(cand):
                out.append(int(cand[score[cand].argmax()]))
        if len(out) < n:
            out += [i for i in self.baseline_topseller(ctx, 2 * n) if i not in out][:n - len(out)]
        return out

    # ---------- Platzierungen

    def fuer_produkt(self, product_id, customer_id=None, n=TOP_N, extra=None):
        ctx = self.kontext(customer_id, items=[product_id], extra=extra)
        return self.empfehlen(ctx, "produkt", n)

    def fuer_warenkorb(self, items, customer_id=None, n=TOP_N, extra=None):
        ctx = self.kontext(customer_id, items=items, extra=extra)
        return self.empfehlen(ctx, "warenkorb", n)

    def fuer_kunde(self, customer_id, n=12, extra=None):
        return self.empfehlen(self.kontext(customer_id, extra=extra), "home", n)

    def fuer_segment(self, segment, n=12):
        p = self.nb_profil({k: v for k, v in segment.items() if v})
        p[[i for i in self.sperre if 0 < i < self.N]] = 0
        p[self.db <= 0] = 0
        return np.argsort(-p)[:n].tolist(), p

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


def evaluiere(kaeufe, kunden, ranker, n_kunden=10000, k=TOP_N):
    """Offline-Evaluation mit Zeit-Split: Top-Seller- und Apriori-Baseline gegen das KI-System, je Top 5,
    mit denselben Kunden, demselben Zeitraum und denselben festen Regeln. Dazu die Trade-off-Kurve über λ."""
    engine = Engine(TEST_CUTOFF, kaeufe, kunden, ranker=ranker)
    ki = f"KI-System (λ = {LAMBDA_STANDARD:g})"
    namen = ["Top-Seller 30 Tage (Baseline)", "Apriori Unterkategorien (Baseline)", ki]
    zeilen = {name: [] for name in namen}
    kurve = {lam: [] for lam in LAMBDAS}
    kand_treffer = kand_gesamt = 0
    for cid, gekauft in stichprobe(engine, kaeufe, n_kunden, 2).items():
        ctx = engine.kontext(cid)
        F = engine.merkmale(ctx)
        df = engine.bewerten(ctx, "home", F=F)
        kand_treffer += len(gekauft & set(df.index))
        kand_gesamt += len(gekauft)

        def messen(recs):
            kz = engine.kennzahlen(ctx, recs, F)
            treffer = [r for r in recs if r in gekauft]
            return {"hit": bool(treffer), "precision": len(treffer) / k, "erw_db": float(kz["erw_db"].sum()),
                    "real_db": float(engine.db[treffer].sum()), "n": len(recs), "recs": recs,
                    "verstoesse": engine.verstoesse(ctx, recs)}

        for lam in LAMBDAS:
            kurve[lam].append(messen(engine.top(engine.auswaehlen(df, k, lam))))
        zeilen[namen[0]].append(messen(engine.baseline_topseller(ctx, k)))
        zeilen[namen[1]].append(messen(engine.baseline_apriori(ctx, k)))
        zeilen[ki].append(kurve[LAMBDA_STANDARD][-1])

    def zusammenfassen(rows):
        n_recs = max(sum(r["n"] for r in rows), 1)
        return {f"Hit-Rate@{k}": float(np.mean([r["hit"] for r in rows])),
                f"Precision@{k}": float(np.mean([r["precision"] for r in rows])),
                "Abdeckung": len({p for r in rows for p in r["recs"]}) / (engine.N - 1),
                "Erw. DB je Warenkorb": float(np.mean([r["erw_db"] for r in rows])),
                "Real. DB je 1.000 Empf.": sum(r["real_db"] for r in rows) / n_recs * 1000,
                "Regelverstöße": sum(r["verstoesse"] for r in rows) / n_recs}

    basis = zusammenfassen(zeilen[namen[0]])
    ergebnis = []
    for name in namen:
        z = zusammenfassen(zeilen[name])
        z["Uplift erw. DB"] = z["Erw. DB je Warenkorb"] / basis["Erw. DB je Warenkorb"] - 1
        ergebnis.append({"Strategie": name, **z})
    ki_z = ergebnis[-1]
    hit = f"Hit-Rate@{k}"
    hit_aenderung = ki_z[hit] / basis[hit] - 1 if basis[hit] else 0.0
    modell = RetourenModell.laden(cache("retouren.json"))
    out = {"stichtag_training": f"{TRAIN_CUTOFF:%d.%m.%Y}", "stichtag_test": f"{TEST_CUTOFF:%d.%m.%Y}",
           "label_tage": LABEL_TAGE, "kunden": len(zeilen[ki]), "k": k,
           "lambda_standard": LAMBDA_STANDARD, "lambda_max": LAMBDA_MAX,
           "kandidaten_recall": kand_treffer / kand_gesamt, "ergebnis": ergebnis,
           "kurve": [{"lambda": lam, **zusammenfassen(rows)} for lam, rows in kurve.items()],
           "erfolgskriterium": {"db_uplift": ki_z["Uplift erw. DB"], "hitrate_aenderung": hit_aenderung,
                                "erfuellt": ki_z["Uplift erw. DB"] >= 0.10 and hit_aenderung >= -0.05},
           "retourenmodell": modell.g["guete"] if modell else None}
    json.dump(out, open(cache("evaluation.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return out


def lade_evaluation():
    path = cache("evaluation.json")
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # λ in der Windows-Konsole
    kaeufe, kunden = lade_kaeufe(), lade_kunden()
    lade_produkte()
    print("Trainiere Retourenmodell ...")
    print("  ", trainiere_retourenmodell().g["guete"])
    ranker = trainiere_ranker(kaeufe, kunden)
    for f, w in sorted(zip(FEATURES, ranker.g["w"]), key=lambda x: -abs(x[1])):
        print(f"  {f:18s} {w:+.3f}")
    ev = evaluiere(kaeufe, kunden, ranker)
    print(f"Kandidaten-Recall Test: {ev['kandidaten_recall']:.2%}")
    pd.set_option("display.width", 200)
    print(pd.DataFrame(ev["ergebnis"]).to_string(index=False))
    print(pd.DataFrame(ev["kurve"]).to_string(index=False))
    print("Erfolgskriterium:", ev["erfolgskriterium"])
    Engine(kaeufe=kaeufe, kunden=kunden)  # Produktiv-Artefakte (alle Daten) vorbauen
