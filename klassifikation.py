import os
import numpy as np
import pandas as pd

base = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(base, "Global Fashion")
CACHE = os.path.join(DATA, "klassifikation.csv")

FEATURES = ["Gender", "Altersgruppe", "Country"]
ALPHA = 1  # Laplace-Glättung


def lade_kaeufe():
    """Verkaufszeilen mit Geschlecht, Altersgruppe (10er-Cluster) und Land des Kunden."""
    t = pd.read_csv(os.path.join(DATA, "transactions.csv"),
                    usecols=["Customer ID", "Product ID", "Date", "Transaction Type"])
    t = t[t["Transaction Type"] == "Sale"]
    c = pd.read_csv(os.path.join(DATA, "customers.csv"),
                    usecols=["Customer ID", "Country", "Gender", "Date Of Birth"])
    df = t.merge(c, on="Customer ID")

    # Alter zum Kaufzeitpunkt, in 10-Jahres-Cluster eingeteilt (20-30, 30-40, ...)
    age = (pd.to_datetime(df["Date"]) - pd.to_datetime(df["Date Of Birth"])).dt.days // 365.25
    lower = (age // 10 * 10).astype(int)
    df["Altersgruppe"] = lower.astype(str) + "-" + (lower + 10).astype(str)
    return df[["Product ID"] + FEATURES]


def trainiere(df):
    """Naive Bayes: Häufigkeit je Produkt und je Produkt x Merkmalswert."""
    model = df.groupby("Product ID").size().rename("n").to_frame()
    for f in FEATURES:
        counts = pd.crosstab(df["Product ID"], df[f])
        counts.columns = [f"{f}={v}" for v in counts.columns]
        model = model.join(counts)
    return model.fillna(0)


def werte(model, feature):
    """Alle Ausprägungen eines Merkmals, die im Modell vorkommen."""
    prefix = f"{feature}="
    return [c[len(prefix):] for c in model.columns if c.startswith(prefix)]


def vorhersage(model, gender, altersgruppe, country):
    """P(Produkt | Geschlecht, Altersgruppe, Land), absteigend sortiert."""
    n = model["n"]
    log_p = np.log(n / n.sum())
    for f, v in zip(FEATURES, [gender, altersgruppe, country]):
        k = len(werte(model, f))
        count = model.get(f"{f}={v}", 0)
        log_p += np.log((count + ALPHA) / (n + ALPHA * k))
    p = np.exp(log_p - log_p.max())
    return (p / p.sum()).rename("Wahrscheinlichkeit").sort_values(ascending=False)


def lade_modell():
    """Modell aus dem Cache laden oder einmalig trainieren."""
    if os.path.exists(CACHE):
        return pd.read_csv(CACHE, index_col="Product ID")
    print("Trainiere Klassifikationsmodell (einmalig, ca. 1 Minute) ...")
    model = trainiere(lade_kaeufe())
    model.to_csv(CACHE)
    return model


def evaluiere(top_k=10, test_anteil=0.2):
    """Top-k-Trefferquote auf einem Hold-out-Set im Vergleich zu 'meistverkaufte Produkte'."""
    df = lade_kaeufe()
    test = df.sample(frac=test_anteil, random_state=42)
    model = trainiere(df.drop(test.index))

    treffer = 0
    for (g, a, c), gruppe in test.groupby(FEATURES):
        top = vorhersage(model, g, a, c).index[:top_k]
        treffer += gruppe["Product ID"].isin(top).sum()
    baseline = test["Product ID"].isin(model["n"].nlargest(top_k).index).sum()
    print(f"Top-{top_k}-Trefferquote Naive Bayes: {treffer / len(test):.3%}")
    print(f"Top-{top_k}-Trefferquote Bestseller:  {baseline / len(test):.3%}")


if __name__ == "__main__":
    model = lade_modell()
    print(vorhersage(model, "F", "20-30", "Deutschland").head(10))
    evaluiere()
