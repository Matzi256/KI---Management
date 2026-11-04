import os
import pandas as pd

base = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(base, "Global Fashion")
CACHE_KAEUFE = os.path.join(DATA, "kaeufe.pkl")
CACHE_KUNDEN = os.path.join(DATA, "kunden.pkl")


def lade_kaeufe():
    """Alle Transaktionszeilen (Verkäufe und Rückgaben), kompakt für schnelle Abfragen."""
    if os.path.exists(CACHE_KAEUFE):
        return pd.read_pickle(CACHE_KAEUFE)
    print("Lade Transaktionen (einmalig) ...")
    t = pd.read_csv(os.path.join(DATA, "transactions.csv"),
                    usecols=["Customer ID", "Product ID", "Size", "Quantity", "Date",
                             "Line Total", "Currency Symbol", "Transaction Type"])
    t["Date"] = pd.to_datetime(t["Date"])
    for col in ["Size", "Currency Symbol", "Transaction Type"]:
        t[col] = t[col].astype("category")
    t.to_pickle(CACHE_KAEUFE)
    return t


def lade_kunden():
    """Kundenstammdaten mit Customer ID als Index."""
    if os.path.exists(CACHE_KUNDEN):
        return pd.read_pickle(CACHE_KUNDEN)
    c = pd.read_csv(os.path.join(DATA, "customers.csv"),
                    usecols=["Customer ID", "Name", "Country", "Gender", "Date Of Birth"],
                    index_col="Customer ID")
    c["Date Of Birth"] = pd.to_datetime(c["Date Of Birth"])
    c["Country"] = c["Country"].astype("category")
    c["Gender"] = c["Gender"].astype("category")
    c.to_pickle(CACHE_KUNDEN)
    return c


def kaeufer(kaeufe, kunden, product_id):
    """Alle Kunden, die ein Produkt gekauft haben, mit Anzahl und letztem Kaufdatum."""
    sales = kaeufe[(kaeufe["Product ID"].values == product_id)
                   & (kaeufe["Transaction Type"] == "Sale").values]
    per_customer = sales.groupby("Customer ID").agg(Kaeufe=("Date", "size"), Zuletzt=("Date", "max"))
    stichtag = kaeufe["Date"].max()
    result = per_customer.join(kunden)
    result["Alter"] = (stichtag - result["Date Of Birth"]).dt.days // 365.25
    return result.sort_values("Zuletzt", ascending=False)


def historie(kaeufe, customer_id):
    """Alle Transaktionen eines Kunden, chronologisch."""
    return kaeufe[kaeufe["Customer ID"].values == customer_id].sort_values("Date")
