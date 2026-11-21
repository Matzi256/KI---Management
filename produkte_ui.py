import os
import tkinter as tk
from tkinter import ttk
import numpy as np
import pandas as pd
from apriori import lade_regeln
from empfehlungen import FEATURES, Engine, lade_evaluation
from shop_server import db, web_kaeufe
from klassifikation import lade_modell, vorhersage, werte
from kunden import lade_kaeufe, lade_kunden, kaeufer, historie

# Produkte aus dem lokalen Dataset-Ordner einlesen
base = os.path.dirname(os.path.abspath(__file__))
products = pd.read_csv(os.path.join(base, "Global Fashion", "products.csv"))
products["Color"] = products["Color"].fillna("")
rules = lade_regeln()
rules_by_product = {a: df for a, df in rules.groupby("A")}
model = lade_modell()
kaeufe = lade_kaeufe()
kunden = lade_kunden()
engine = Engine(kaeufe=kaeufe, kunden=kunden, datum=pd.Timestamp.today())  # dieselbe Engine wie im Web-Shop

COLUMNS = ["Product ID", "Category", "Sub Category", "Description EN", "Color", "Sizes", "Production Cost"]
WIDTHS  = [80, 90, 170, 320, 90, 110, 110]
ALLE = "Alle"
TOP_N = 100

root = tk.Tk()
root.title("Global Fashion – Produkte (interne Sicht)")
root.geometry("1400x850")

# Umschalter zwischen den Analysen
mode_bar = ttk.Frame(root, padding=(8, 8, 8, 0))
mode_bar.pack(fill="x")
ttk.Label(mode_bar, text="Analyse:").pack(side="left")
mode_var = tk.StringVar(value="apriori")
for value, text in [("apriori", "Apriori (Warenkorb)"), ("klassifikation", "Klassifikation (Kundenprofil)"),
                    ("kombiniert", "Kombiniert (Warenkorb + Kundenprofil)"),
                    ("engine_produkt", "Engine: Produktseite"), ("engine_kunde", "Engine: Kunde")]:
    ttk.Radiobutton(mode_bar, text=text, value=value, variable=mode_var,
                    style="Toolbutton").pack(side="left", padx=(4, 0))
ttk.Button(mode_bar, text="Shop-Monitor", command=lambda: show_monitor()).pack(side="right")

# Filterleiste
bar = ttk.Frame(root, padding=8)
bar.pack(fill="x")

ttk.Label(bar, text="Suche:").pack(side="left")
search_var = tk.StringVar()
ttk.Entry(bar, textvariable=search_var, width=30).pack(side="left", padx=(4, 12))

ttk.Label(bar, text="Kategorie:").pack(side="left")
cat_var = tk.StringVar(value=ALLE)
cat_box = ttk.Combobox(bar, textvariable=cat_var, state="readonly", width=14,
                       values=[ALLE] + sorted(products["Category"].unique()))
cat_box.pack(side="left", padx=(4, 12))

ttk.Label(bar, text="Unterkategorie:").pack(side="left")
sub_var = tk.StringVar(value=ALLE)
sub_box = ttk.Combobox(bar, textvariable=sub_var, state="readonly", width=24)
sub_box.pack(side="left", padx=(4, 12))

count_label = ttk.Label(bar)
count_label.pack(side="right")

# Kundenfilter für die aufgeklappten Käuferlisten
customer_bar = ttk.Frame(root, padding=(8, 0, 8, 8))
customer_bar.pack(fill="x")
ttk.Label(customer_bar, text="Kundenfilter –").pack(side="left")
customer_filter = {}
for column, label, values in [("Gender", "Geschlecht:", ["M", "F", "D"]),
                              ("Altersgruppe", "Altersgruppe:", werte(model, "Altersgruppe")),
                              ("Country", "Land:", list(kunden["Country"].cat.categories))]:
    ttk.Label(customer_bar, text=label).pack(side="left", padx=(8, 0))
    customer_filter[column] = tk.StringVar(value=ALLE)
    box = ttk.Combobox(customer_bar, textvariable=customer_filter[column], state="readonly", width=14,
                       values=[ALLE] + values)
    box.pack(side="left", padx=(4, 0))
    box.bind("<<ComboboxSelected>>", lambda e: reset_customer_rows())

# Tabelle mit Scrollbar
frame = ttk.Frame(root, padding=(8, 0, 8, 8))
frame.pack(fill="both", expand=True)


def make_table(parent, columns, widths, left_cols, height=8, expandable=False):
    table = ttk.Treeview(parent, columns=columns, show="tree headings" if expandable else "headings",
                         height=height)
    scrollbar = ttk.Scrollbar(parent, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    table.pack(side="left", fill="both", expand=True)
    table.column("#0", width=28 if expandable else 0, stretch=False)
    for col, width in zip(columns, widths):
        table.heading(col, text=col)
        table.column(col, width=width, anchor="w" if col in left_cols else "e")
    if expandable:
        table.bind("<<TreeviewOpen>>", lambda e: load_customers(table))
        table.bind("<<TreeviewSelect>>", lambda e: on_customer_select(table))
    return table


# Aufklappbare Produktzeilen: Kinder = Kunden, die das Produkt gekauft haben
def insert_product_row(table, product_id, values, tags=()):
    iid = table.insert("", "end", iid=f"p{product_id}", values=values, tags=tags)
    table.insert(iid, "end", iid=f"{iid}_laden", values=["…"])  # Platzhalter, damit das ▸ erscheint


def filtered_buyers(product_id):
    buyers = kaeufer(kaeufe, kunden, product_id)
    lower = (buyers["Alter"] // 10 * 10).astype(int)
    buyers["Altersgruppe"] = lower.astype(str) + "-" + (lower + 10).astype(str)
    for column, var in customer_filter.items():
        if var.get() != ALLE:
            buyers = buyers[buyers[column] == var.get()]
    return buyers


def load_customers(table):
    iid = table.focus()
    if iid.startswith("p") and table.exists(f"{iid}_laden"):
        fill_customers(table, iid)


def fill_customers(table, iid):
    table.delete(*table.get_children(iid))
    columns = table["columns"]
    id_col, text_col = columns.index("Product ID"), columns.index("Description EN")
    buyers = filtered_buyers(int(iid[1:]))
    if buyers.empty:
        values = [""] * len(columns)
        values[text_col] = "Keine Kunden passend zum Kundenfilter"
        table.insert(iid, "end", iid=f"{iid}_leer", values=values)
    for cid, r in buyers.iterrows():
        values = [""] * len(columns)
        values[id_col] = f"Kunde {cid}"
        values[text_col] = (f"{r['Name']} · {r['Gender']} · {r['Alter']:.0f} J. · {r['Country']} · "
                            f"{r['Kaeufe']}× gekauft, zuletzt {r['Zuletzt']:%d.%m.%Y}")
        table.insert(iid, "end", iid=f"{iid}_k{cid}", values=values)


def reset_customer_rows():
    """Nach Änderung des Kundenfilters: geöffnete Zeilen neu laden, andere zurücksetzen."""
    for table in (rec_tree, cls_tree, combo_tree, engine_tree):
        for iid in table.get_children():
            if table.item(iid, "open"):
                fill_customers(table, iid)
            elif not table.exists(f"{iid}_laden"):
                table.delete(*table.get_children(iid))
                table.insert(iid, "end", iid=f"{iid}_laden", values=["…"])


def on_customer_select(table):
    selection = table.selection()
    if selection and "_k" in selection[0]:
        show_customer_history(int(selection[0].split("_k")[1]))


# Fenster mit allen Käufen eines Kunden
history_windows = {}


def show_customer_history(customer_id):
    if customer_id in history_windows and history_windows[customer_id].winfo_exists():
        history_windows[customer_id].lift()
        return
    k = kunden.loc[customer_id]
    win = tk.Toplevel(root)
    win.title(f"Kunde {customer_id} – {k['Name']}")
    win.geometry("1000x450")
    history_windows[customer_id] = win

    h = historie(kaeufe, customer_id)
    # Bestellungen aus dem Web-Shop gehören zur Historie
    with db() as con:
        web = pd.read_sql("SELECT ts, product, size, qty, price FROM orders WHERE customer = ?", con,
                          params=(customer_id,))
    if len(web):
        h = pd.concat([h, pd.DataFrame({"Date": pd.to_datetime(web["ts"]), "Transaction Type": "Web-Shop",
                                        "Product ID": web["product"], "Size": web["size"], "Quantity": web["qty"],
                                        "Line Total": web["price"] * web["qty"], "Currency Symbol": "$"})])
    h = h.merge(products, on="Product ID", how="left")
    sales = h[h["Transaction Type"] != "Return"]
    head = ttk.Frame(win, padding=8)
    head.pack(fill="x")
    ttk.Label(head, text=f"{k['Name']} · {k['Gender']} · geb. {k['Date Of Birth']:%d.%m.%Y} · {k['Country']}  —  "
                         f"{len(sales)} gekaufte Artikel ({len(web)} im Web-Shop), "
                         f"{sales['Product ID'].nunique()} verschiedene Produkte, "
                         f"{(h['Transaction Type'] == 'Return').sum()} Rückgaben").pack(side="left")
    ttk.Button(head, text="Engine-Empfehlungen", command=lambda: show_engine_for(customer_id)).pack(side="right")
    table_frame = ttk.Frame(win, padding=(8, 0, 8, 8))
    table_frame.pack(fill="both", expand=True)
    table = make_table(table_frame,
                       ["Datum", "Typ", "Product ID", "Category", "Sub Category", "Description EN",
                        "Size", "Menge", "Betrag"],
                       [120, 60, 80, 90, 160, 300, 50, 60, 90],
                       ("Datum", "Typ", "Category", "Sub Category", "Description EN", "Size"), height=15)
    cols = ["Date", "Transaction Type", "Product ID", "Category", "Sub Category", "Description EN",
            "Size", "Quantity", "Line Total", "Currency Symbol"]
    for date, typ, pid, cat, sub, desc, size, qty, total, currency in h[cols].itertuples(index=False):
        table.insert("", "end", values=[f"{date:%d.%m.%Y %H:%M}", typ, pid, cat, sub, desc, size, qty,
                                        f"{total:.2f} {currency}"])


# Apriori: Empfehlungen zum ausgewählten Produkt
rec_frame = ttk.LabelFrame(root, text="Passende Produkte – Produkt anklicken", padding=8)
rec_tree = make_table(rec_frame,
                      ["Product ID", "Sub Category", "Description EN", "Confidence", "Lift", "Gemeinsame Käufe"],
                      [110, 170, 460, 100, 80, 120], ("Product ID", "Sub Category", "Description EN"),
                      expandable=True)

# Kundenprofil für Klassifikation und kombinierten Modus
profile_bar = ttk.Frame(root, padding=(8, 0, 8, 6))
profile = {}
for feature, label, default in [("Gender", "Geschlecht:", "F"),
                                ("Altersgruppe", "Altersgruppe:", "20-30"),
                                ("Country", "Land:", "Deutschland")]:
    ttk.Label(profile_bar, text=label).pack(side="left")
    profile[feature] = tk.StringVar(value=default)
    box = ttk.Combobox(profile_bar, textvariable=profile[feature], state="readonly", width=14,
                       values=werte(model, feature))
    box.pack(side="left", padx=(4, 12))
    box.bind("<<ComboboxSelected>>", lambda e: on_select())
selected_label = ttk.Label(profile_bar)
selected_label.pack(side="right")

# Klassifikation: wahrscheinlichste Produkte für ein Kundenprofil
cls_frame = ttk.LabelFrame(root, text="Wahrscheinlichste Produkte für das Kundenprofil (Naive Bayes)", padding=8)
cls_tree = make_table(cls_frame,
                      ["Rang", "Product ID", "Category", "Sub Category", "Description EN",
                       "Wahrscheinlichkeit", "vs. Durchschnitt"],
                      [50, 110, 90, 170, 460, 120, 110], ("Product ID", "Category", "Sub Category", "Description EN"),
                      expandable=True)

# Kombiniert: Apriori-Kandidaten des Produkts, gewichtet mit dem Kundenprofil
combo_frame = ttk.LabelFrame(root, text="Empfehlungen für Produkt und Kundenprofil – Produkt anklicken", padding=8)
combo_tree = make_table(combo_frame,
                        ["Product ID", "Sub Category", "Description EN", "Confidence", "Profil-Lift",
                         "Kombi-Wahrscheinlichkeit", "Gemeinsame Käufe"],
                        [110, 170, 400, 100, 90, 160, 120], ("Product ID", "Sub Category", "Description EN"),
                        expandable=True)
# Engine: dieselbe Pipeline wie im Web-Shop, mit allen Kandidaten, Merkmalen und Geschäftsregeln
engine_frame = ttk.LabelFrame(root, text="Engine", padding=8)
engine_bar = ttk.Frame(engine_frame)
engine_bar.pack(fill="x", pady=(0, 4))
ttk.Label(engine_bar, text="Kundennummer:").pack(side="left")
engine_customer = tk.StringVar()
engine_entry = ttk.Entry(engine_bar, textvariable=engine_customer, width=12)
engine_entry.pack(side="left", padx=(4, 6))
engine_entry.bind("<Return>", lambda e: on_select())
ttk.Button(engine_bar, text="Anzeigen", command=lambda: on_select()).pack(side="left")
ttk.Button(engine_bar, text="Zufälliger Kunde", command=lambda: random_customer()).pack(side="left", padx=6)
ttk.Button(engine_bar, text="Kaufhistorie", command=lambda: engine_customer_id() and
           show_customer_history(engine_customer_id())).pack(side="left")
engine_hint = ttk.Label(engine_bar, foreground="gray40")
engine_hint.pack(side="left", padx=12)
engine_info = ttk.Label(engine_frame, justify="left")
engine_info.pack(fill="x", pady=(0, 6))
engine_table_frame = ttk.Frame(engine_frame)
engine_table_frame.pack(fill="both", expand=True)
ENGINE_COLUMNS = ["Rang", "Product ID", "Sub Category", "Description EN", "Preis", "Quellen",
                  "CF", "Sub-Regel", "Sequenz", "Profil", "Score", "Status"]
engine_tree = make_table(engine_table_frame, ENGINE_COLUMNS,
                         [45, 110, 150, 270, 65, 170, 50, 65, 60, 55, 70, 220],
                         ("Product ID", "Sub Category", "Description EN", "Quellen", "Status"), height=9,
                         expandable=True)
engine_tree.tag_configure("empfohlen", foreground="#7a2430")
engine_tree.tag_configure("gefiltert", foreground="gray55")
MODE_FRAMES = {"apriori": rec_frame, "klassifikation": cls_frame, "kombiniert": combo_frame,
               "engine_produkt": engine_frame, "engine_kunde": engine_frame}
demo_customers = []

tree = ttk.Treeview(frame, columns=COLUMNS, show="headings")
scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
tree.configure(yscrollcommand=scroll.set)
scroll.pack(side="right", fill="y")
tree.pack(side="left", fill="both", expand=True)

sort_state = {"col": "Product ID", "asc": True}


def update_subcategories():
    df = products if cat_var.get() == ALLE else products[products["Category"] == cat_var.get()]
    sub_box["values"] = [ALLE] + sorted(df["Sub Category"].unique())
    if sub_var.get() not in sub_box["values"]:
        sub_var.set(ALLE)


def filtered_products():
    df = products
    if cat_var.get() != ALLE:
        df = df[df["Category"] == cat_var.get()]
    if sub_var.get() != ALLE:
        df = df[df["Sub Category"] == sub_var.get()]
    text = search_var.get().strip()
    if text:
        df = df[df["Description DE"].str.contains(text, case=False, na=False)
                | df["Description EN"].str.contains(text, case=False, na=False)
                | df["Product ID"].astype(str).eq(text)]
    return df


def refresh(*_):
    df = filtered_products().sort_values(sort_state["col"], ascending=sort_state["asc"])

    tree.delete(*tree.get_children())
    for row in df[COLUMNS].itertuples(index=False):
        values = list(row)
        values[-1] = f"{values[-1]:.2f} €"
        tree.insert("", "end", values=values)
    count_label.config(text=f"{len(df):,} von {len(products):,} Produkten".replace(",", "."))
    if mode_var.get() == "klassifikation":
        show_classification()


def sort_by(col):
    if sort_state["col"] == col:
        sort_state["asc"] = not sort_state["asc"]
    else:
        sort_state.update(col=col, asc=True)
    refresh()


def selected_product():
    selection = tree.selection()
    return int(tree.item(selection[0], "values")[0]) if selection else None


def show_recommendations():
    product_id = selected_product()
    if product_id is None:
        return
    name = products.loc[products["Product ID"] == product_id, "Description EN"].iloc[0]
    rec_tree.delete(*rec_tree.get_children())

    recs = rules_by_product.get(product_id)
    if recs is None:
        rec_frame.config(text=f"Passende Produkte zu {product_id} – {name}: keine Regeln gefunden")
        return
    rec_frame.config(text=f"Passende Produkte zu {product_id} – {name} ({len(recs)} Regeln)")
    recs = recs.merge(products, left_on="B", right_on="Product ID")
    recs = recs.sort_values(["Confidence", "Lift"], ascending=False)
    for b, sub, desc, conf, lift, n in recs[["B", "Sub Category", "Description EN", "Confidence", "Lift", "Anzahl"]].itertuples(index=False):
        insert_product_row(rec_tree, b, [b, sub, desc, f"{conf:.2%}", f"{lift:.1f}", n])


def show_classification():
    probs = vorhersage(model, *(profile[f].get() for f in ["Gender", "Altersgruppe", "Country"]))
    ranking = probs.to_frame().assign(Rang=range(1, len(probs) + 1))

    # Nur Produkte, die zum aktuellen Filter passen, die Top N davon anzeigen
    top = filtered_products().join(ranking, on="Product ID").nsmallest(TOP_N, "Rang")
    cls_tree.delete(*cls_tree.get_children())
    for rang, pid, cat, sub, desc, p in top[["Rang", "Product ID", "Category", "Sub Category",
                                            "Description EN", "Wahrscheinlichkeit"]].itertuples(index=False):
        insert_product_row(cls_tree, pid, [rang, pid, cat, sub, desc, f"{p:.4%}", f"{p * len(probs):.2f}×"])

    product_id = selected_product()
    if product_id is None or product_id not in ranking.index:
        selected_label.config(text="")
    else:
        r = ranking.loc[product_id]
        rang = f"{int(r['Rang']):,} von {len(probs):,}".replace(",", ".")
        selected_label.config(text=f"Produkt {product_id}: {r['Wahrscheinlichkeit']:.4%}, Rang {rang}")


def show_combined():
    product_id = selected_product()
    if product_id is None:
        return
    name = products.loc[products["Product ID"] == product_id, "Description EN"].iloc[0]
    combo_tree.delete(*combo_tree.get_children())

    recs = rules_by_product.get(product_id)
    if recs is None:
        combo_frame.config(text=f"Empfehlungen zu {product_id} – {name}: keine Apriori-Regeln gefunden")
        return

    # Unter der Annahme, dass Warenkorb und Profil unabhängig sind (gegeben B):
    # P(B | A, Profil) ∝ P(B | A) · P(B | Profil) / P(B) = Confidence · Profil-Lift
    probs = vorhersage(model, *(profile[f].get() for f in ["Gender", "Altersgruppe", "Country"]))
    prior = model["n"] / model["n"].sum()
    recs = recs.assign(**{"Profil-Lift": recs["B"].map(probs / prior)})
    score = recs["Confidence"] * recs["Profil-Lift"]
    recs = recs.assign(Kombi=score / score.sum()).merge(products, left_on="B", right_on="Product ID")
    recs = recs.sort_values("Kombi", ascending=False)

    combo_frame.config(text=f"Empfehlungen zu {product_id} – {name} für {profile['Gender'].get()}, "
                            f"{profile['Altersgruppe'].get()}, {profile['Country'].get()} ({len(recs)} Kandidaten)")
    cols = ["B", "Sub Category", "Description EN", "Confidence", "Profil-Lift", "Kombi", "Anzahl"]
    for b, sub, desc, conf, lift, kombi, n in recs[cols].itertuples(index=False):
        insert_product_row(combo_tree, b, [b, sub, desc, f"{conf:.2%}", f"{lift:.2f}×", f"{kombi:.2%}", n])


def engine_customer_id():
    value = engine_customer.get().strip()
    return int(value) if value.isdigit() and int(value) in kunden.index else None


def random_customer():
    if not demo_customers:  # aktive Kunden mit mehreren Käufen
        counts = pd.Series(engine.h_cust).value_counts()
        demo_customers.extend(counts[counts.between(8, 20)].index[:5000])
    engine_customer.set(str(np.random.choice(demo_customers)))
    on_select()


def show_engine_for(customer_id):
    engine_customer.set(str(customer_id))
    mode_var.set("engine_kunde")
    root.lift()


def fill_engine_table(df):
    engine_tree.delete(*engine_tree.get_children())
    df = pd.concat([df[df["status"] == "empfohlen"].sort_values("rang"),
                    df[df["status"] != "empfohlen"].sort_values("score", ascending=False)]).head(TOP_N + 50)
    for pid, r in df.iterrows():
        p = engine.produkte.loc[pid]
        tag = "empfohlen" if r["status"] == "empfohlen" else "" if r["status"] == "Reserve" else "gefiltert"
        insert_product_row(engine_tree, pid, [
            r["rang"] or "", pid, p["sub"], p["name"], f"{p['price']:.2f}", r["quellen"],
            f"{r['cf']:.2f}", f"{np.exp(r['subregel']):.3f}×", f"{r['sequenz']:.1%}", f"{r['profil']:+.2f}",
            f"{r['score']:.5f}", r["status"]], tags=(tag,))


def show_engine():
    cid = engine_customer_id()
    if engine_customer.get().strip() and cid is None:
        engine_hint.config(text="Unbekannte Kundennummer")
    extra = web_kaeufe(cid)
    if mode_var.get() == "engine_produkt":
        engine_hint.config(text="optional: eingeloggter Kunde (Größe, Profil, schon Gekauftes)")
        product_id = selected_product()
        if product_id is None:
            engine_frame.config(text="Engine: Produktseite – Produkt anklicken")
            return
        df = engine.fuer_produkt(product_id, cid, n=6, extra=extra)
        engine_frame.config(text=f"Engine: Produktseite zu {product_id} – {engine.produkte.at[product_id, 'name']}"
                                 + (f", eingeloggt als Kunde {cid}" if cid else ", Gast"))
        engine_info.config(text="Website: die ersten 2 Empfehlungen als Bundle „Frequently bought together“ (−10 % auf die "
                                "Ergänzungen), die nächsten 4 als „Customers also bought“.  "
                                "Substitute aus derselben Unterkategorie werden ausgefiltert.")
    else:
        engine_hint.config(text="")
        if cid is None:
            engine_frame.config(text="Engine: Kunde – Kundennummer eingeben oder zufälligen Kunden wählen")
            engine_info.config(text="")
            engine_tree.delete(*engine_tree.get_children())
            return
        df = engine.fuer_kunde(cid, 12, extra=extra)
        ctx = engine.kontext(cid, extra=extra)
        k = ctx["kunde"]
        kategorie = {i: c for c, i in engine.cat_codes.items()}
        mail = engine.follow_up_email(cid, extra=extra)
        engine_frame.config(text=f"Engine: Kunde {cid} – {k['name']}  (Website: „Picked for you“ auf der Startseite)")
        info = (f"{k['Gender']} · {k['alter']} J. ({k['Altersgruppe']}) · {k['Country']} · {len(ctx['gekauft'])} Produkte gekauft · "
                f"letzter Kauf {ctx['tage_seit_kauf']} Tage vor dem Stichtag {engine.bis:%d.%m.%Y} · "
                f"übliche Größen: {', '.join(f'{kategorie[c]} {s}' for c, s in sorted(ctx['sizes'].items())) or '–'}")
        if mail:
            info += (f"\nFollow-up-E-Mail (Sequenzmodell): {mail['tage_nach_kauf']} Tage nach dem letzten Kauf, "
                     f"Themen: " + ", ".join(f"{s} ({p:.1%})" for s, p in mail["naechste_subs"])
                     + f" → Produkte {', '.join(map(str, mail['produkte']))}")
        engine_info.config(text=info)
    fill_engine_table(df)


def on_select(_=None):
    {"apriori": show_recommendations, "klassifikation": show_classification,
     "kombiniert": show_combined, "engine_produkt": show_engine, "engine_kunde": show_engine}[mode_var.get()]()


def switch_mode(*_):
    for f in [profile_bar, *MODE_FRAMES.values()]:
        f.pack_forget()
    if mode_var.get() in ("klassifikation", "kombiniert"):
        profile_bar.pack(fill="x")
    selected_label.config(text="")
    MODE_FRAMES[mode_var.get()].pack(fill="both", padx=8, pady=(0, 8))
    on_select()


for col, width in zip(COLUMNS, WIDTHS):
    tree.heading(col, text=col, command=lambda c=col: sort_by(c))
    tree.column(col, width=width, anchor="e" if col in ("Product ID", "Production Cost") else "w")

# Shop-Monitor: Offline-Evaluation, Ranking-Modell und A/B-Test aus dem Web-Shop
monitor = {}


def show_monitor():
    if monitor.get("win") and monitor["win"].winfo_exists():
        monitor["win"].lift()
        return refresh_monitor()
    win = monitor["win"] = tk.Toplevel(root)
    win.title("Shop-Monitor – Global Fashion")
    win.geometry("1250x820")

    def box(parent, title, columns, widths, height, side=None):
        f = ttk.LabelFrame(parent, text=title, padding=6)
        f.pack(side=side or "top", fill="both", expand=True, padx=4, pady=4)
        return f, make_table(f, columns, widths, (columns[0],), height=height)

    ev = lade_evaluation()
    row1 = ttk.Frame(win)
    row1.pack(fill="both", expand=True, padx=4)
    titel = "Offline-Evaluation – noch nicht gerechnet (python empfehlungen.py)"
    if ev:
        titel = (f"Offline-Evaluation: Training bis {ev['stichtag_training']}, Test ab {ev['stichtag_test']}, "
                 f"Käufe der nächsten {ev['label_tage']} Tage, {ev['kunden']:,} Testkunden · "
                 f"Kandidaten-Recall {ev['kandidaten_recall']:.1%}".replace(",", "."))
    cols = list(ev["ergebnis"][0]) if ev else ["Strategie"]
    _, t = box(row1, titel, cols, [260] + [105] * (len(cols) - 1), 5, side="left")
    for r in (ev["ergebnis"] if ev else []):
        t.insert("", "end", values=[r["Strategie"]] + [f"{v:.3%}" if v < 1 else f"{v:.2f}" for v in list(r.values())[1:]])
    _, t = box(row1, "Ranking-Modell (logistische Regression)", ["Merkmal", "Gewicht"], [140, 80], 5, side="left")
    if engine.ranker:
        for f, w in sorted(zip(FEATURES, engine.ranker.g["w"]), key=lambda x: -abs(x[1])):
            t.insert("", "end", values=[f, f"{w:+.3f}"])

    bar = ttk.Frame(win, padding=(8, 4))
    bar.pack(fill="x")
    ttk.Button(bar, text="Aktualisieren", command=lambda: refresh_monitor()).pack(side="left")
    monitor["stand"] = ttk.Label(bar, foreground="gray40")
    monitor["stand"].pack(side="left", padx=10)
    ttk.Label(bar, text="Variante A = Bestseller (Kontrolle), B = Engine · Website mit ?variant=A oder ?variant=B "
                        "auf eine Gruppe festlegen", foreground="gray40").pack(side="right")

    _, monitor["ab"] = box(win, "A/B-Test im Web-Shop",
                           ["Variante", "Besucher", "Impressions", "Klicks", "CTR", "Adds aus Empf.", "Bestellungen",
                            "Umsatz", "Ø Bestellwert", "Attach-Rate", "Umsatz/Besucher"],
                           [180, 80, 90, 70, 70, 100, 100, 90, 100, 90, 110], 3)
    row2 = ttk.Frame(win)
    row2.pack(fill="both", expand=True, padx=4)
    _, monitor["platz"] = box(row2, "Platzierungen", ["Platzierung", "Variante", "Impressions", "Klicks", "CTR", "Adds"],
                              [140, 70, 90, 70, 70, 60], 9, side="left")
    _, monitor["events"] = box(row2, "Letzte Ereignisse", ["Zeit", "Variante", "Typ", "Platzierung", "Produkt",
                                                            "Wert", "Kunde"],
                               [140, 60, 80, 90, 70, 70, 80], 9, side="left")
    refresh_monitor()


PLATZIERUNGEN = {"home": "Startseite", "bundle": "Bundle (Produkt)", "product": "Auch gekauft (Produkt)",
                 "cart": "Complete the look", "addon": "Gratis-Versand-Add-on"}


def refresh_monitor():
    with db() as con:
        ev = pd.read_sql("SELECT * FROM events", con)
        orders = pd.read_sql("SELECT * FROM orders", con)
    for t in ("ab", "platz", "events"):
        monitor[t].delete(*monitor[t].get_children())
    monitor["stand"].config(text=f"Stand {pd.Timestamp.now():%H:%M:%S} · {len(ev)} Ereignisse, "
                                 f"{orders['order_id'].nunique()} Bestellungen")
    rec = ev["placement"].notna()
    attach = orders.groupby("order_id").agg(variant=("variant", "first"), rec=("placement", lambda x: x.notna().any()))
    for v, name in [("A", "A – Bestseller"), ("B", "B – Engine")]:
        e = ev[ev["variant"] == v]
        imp = e.loc[e["type"] == "impression", "value"].sum()
        klicks = (e["type"] == "click").sum()
        o = e[e["type"] == "order"]
        besucher = e["visitor"].nunique()
        a = attach[attach["variant"] == v]["rec"]
        monitor["ab"].insert("", "end", values=[
            name, besucher, int(imp), klicks, f"{klicks / imp:.1%}" if imp else "–",
            ((e["type"] == "add") & rec[e.index]).sum(), len(o), f"${o['value'].sum():,.2f}",
            f"${o['value'].mean():,.2f}" if len(o) else "–", f"{a.mean():.0%}" if len(a) else "–",
            f"${o['value'].sum() / besucher:,.2f}" if besucher else "–"])
    p = ev[rec]
    for (pl, v), g in p.groupby(["placement", "variant"]):
        imp = g.loc[g["type"] == "impression", "value"].sum()
        klicks = (g["type"] == "click").sum()
        monitor["platz"].insert("", "end", values=[PLATZIERUNGEN.get(pl, pl), v, int(imp), klicks,
                                                   f"{klicks / imp:.1%}" if imp else "–", (g["type"] == "add").sum()])
    for r in ev.sort_values("id", ascending=False).head(60).itertuples():
        monitor["events"].insert("", "end", values=[
            r.ts.replace("T", " "), r.variant, r.type, PLATZIERUNGEN.get(r.placement, r.placement or ""),
            "" if pd.isna(r.product) else int(r.product), "" if pd.isna(r.value) else round(r.value, 2),
            "" if pd.isna(r.customer) else int(r.customer)])


search_var.trace_add("write", refresh)
cat_box.bind("<<ComboboxSelected>>", lambda e: (update_subcategories(), refresh()))
sub_box.bind("<<ComboboxSelected>>", refresh)
tree.bind("<<TreeviewSelect>>", on_select)
mode_var.trace_add("write", switch_mode)

update_subcategories()
refresh()
switch_mode()
root.mainloop()
