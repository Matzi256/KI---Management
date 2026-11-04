import os
import pandas as pd

base = os.path.dirname(os.path.abspath(__file__))
TRANSACTIONS = os.path.join(base, "Global Fashion", "transactions.csv")
CACHE = os.path.join(base, "Global Fashion", "regeln.csv")

# Mindestanzahl gemeinsamer Warenkörbe für ein häufiges Itemset.
# Die Daten sind auf Produktebene sehr dünn (max. 6 gemeinsame Käufe), daher so niedrig.
MIN_SUPPORT_COUNT = 2


def berechne_regeln(min_support_count=MIN_SUPPORT_COUNT):
    """Apriori für 1er- und 2er-Itemsets, liefert Regeln A -> B."""
    t = pd.read_csv(TRANSACTIONS, usecols=["Invoice ID", "Product ID", "Transaction Type"])
    # Ein Warenkorb = eine Rechnung, nur Verkäufe, jedes Produkt einmal pro Korb
    baskets = t[t["Transaction Type"] == "Sale"].drop_duplicates(["Invoice ID", "Product ID"])
    n_baskets = baskets["Invoice ID"].nunique()

    # Schritt 1: häufige 1er-Itemsets
    item_count = baskets["Product ID"].value_counts()
    frequent = item_count[item_count >= min_support_count].index
    baskets = baskets[baskets["Product ID"].isin(frequent)]

    # Schritt 2: Kandidaten-Paare nur aus häufigen Items bilden (Apriori-Prinzip) und zählen
    pairs = baskets.merge(baskets, on="Invoice ID")
    pairs = pairs[pairs["Product ID_x"] < pairs["Product ID_y"]]
    pair_count = pairs.groupby(["Product ID_x", "Product ID_y"]).size().rename("Anzahl").reset_index()
    pair_count = pair_count[pair_count["Anzahl"] >= min_support_count]

    # Schritt 3: Regeln in beide Richtungen ableiten
    ab = pair_count.rename(columns={"Product ID_x": "A", "Product ID_y": "B"})
    ba = pair_count.rename(columns={"Product ID_y": "A", "Product ID_x": "B"})
    rules = pd.concat([ab, ba], ignore_index=True)
    rules["Support"] = rules["Anzahl"] / n_baskets
    rules["Confidence"] = rules["Anzahl"] / rules["A"].map(item_count)
    rules["Lift"] = rules["Confidence"] / (rules["B"].map(item_count) / n_baskets)
    return rules.sort_values(["A", "Confidence"], ascending=[True, False])


def lade_regeln():
    """Regeln aus dem Cache laden oder einmalig berechnen."""
    if os.path.exists(CACHE):
        return pd.read_csv(CACHE)
    print("Berechne Apriori-Regeln (einmalig, ca. 30 Sekunden) ...")
    rules = berechne_regeln()
    rules.to_csv(CACHE, index=False)
    return rules


if __name__ == "__main__":
    rules = lade_regeln()
    print(f"{len(rules):,} Regeln")
    print(rules.sort_values("Confidence", ascending=False).head(10))
