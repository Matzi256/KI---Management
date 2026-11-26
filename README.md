# Global Fashion – Profitorientiertes Cross-Selling

Prototyp zum Projekt **„Cross-Selling eines Onlineshops“** im Modul *KI & Management* (NORDAKADEMIE, I24b/w24, Gruppe 6:
Finn Kobialka, Matthis Laudahn, Phil Petersmann).

> **Hinweis:** Global Fashion ist kein echter Shop. Produkte, Preise, Filialen und Kunden stammen aus dem synthetischen
> Kaggle-Datensatz *Global Fashion Retail Sales*. Es kann nichts gekauft werden, und es wird nichts bezahlt.

Die Leitfrage aus dem Projektplan lautet: *Wie kann ein lernendes Empfehlungssystem relevante und zugleich wirtschaftlich
sinnvolle Cross-Selling-Empfehlungen erzeugen?* Der Prototyp setzt das Konzept aus Projektplan und KI-Business-Canvas
(Ordner `Artefakt 1/`) um. Er besteht aus zwei Sichten auf dieselbe Empfehlungs-Engine:

| Sicht | Für wen | Technik |
|---|---|---|
| **Website** (Kundensicht) | Kundinnen und Kunden: Produkte ansehen, Warenkorb, Empfehlungen ohne wirtschaftliche Details | HTML/CSS/JavaScript, ausgeliefert von `shop_server.py` |
| **Interne Sicht** | E-Commerce-Management, Category Management, Data Science: Scores, Deckungsbeitrag, Baseline-Vergleich, Steuerung, Monitoring | Python/Tkinter (`produkte_ui.py`) |

```mermaid
flowchart LR
  B["Browser<br/>index.html + assets/"] -- "/api/…" --> S["shop_server.py<br/>Webserver (localhost:8000)"]
  S --> E["empfehlungen.py<br/>Empfehlungs-Engine"]
  I["produkte_ui.py<br/>interne Sicht"] --> E
  S <--> DB[("shop.db (SQLite)<br/>Ereignisse, Bestellungen,<br/>λ, Sperr- und Push-Liste")]
  I <--> DB
  E --> D[("Global Fashion/<br/>Kaggle-CSV + engine/-Cache")]
```

Die Website meldet Klicks und Bestellungen (nur mit Einwilligung) an den Server. Die interne Sicht liest diese Daten für
den A/B-Test. Umgekehrt wirken λ, Sperr- und Push-Liste, die das Category Management in der internen Sicht setzt, sofort
auf die Website.

---

## Inhalt des Repositorys

| Datei / Ordner | Inhalt |
|---|---|
| `empfehlungen.py` | Empfehlungs-Engine: Kandidaten, Relevanzmodell, Retourenmodell, Score, Regeln, Baselines, Offline-Evaluation |
| `shop_server.py` | Webserver: liefert die Website aus, beantwortet Empfehlungsanfragen, A/B-Test, Tracking, Steuerung in `shop.db` |
| `produkte_ui.py` | Interne Sicht (Tkinter) |
| `index.html`, `assets/` | Website: `app.js` (Logik), `styles.css` (Gestaltung), `data.js` (Katalog-Auszug und Kennzahlen ohne Umsätze) |
| `apriori.py` | Apriori auf Produktebene (2er-Itemsets), genutzt in der internen Sicht |
| `klassifikation.py` | Naive-Bayes-Modell Produkt ↔ Geschlecht, Altersgruppe, Land |
| `kunden.py` | Laden und Zwischenspeichern von Transaktionen und Kundenstamm |
| `cross-selling.py` | Erstes Explorationsskript (Datenabruf per `kagglehub`), für den Betrieb nicht nötig |
| `Artefakt 1/` | Projektplan und KI-Business-Canvas (PDF) |
| `Allgemeines/` | Arbeitsnotizen und frühere Beschreibungen. Sie geben teilweise einen älteren Stand wieder |
| `Global Fashion/` | Datensatz und Caches. Nicht im Repository, siehe [Installation](#installation-und-start) |

---

## Wie die Empfehlungen entstehen

Die Engine (`empfehlungen.py`) arbeitet in sechs Schritten. Jede Empfehlung auf der Website und in der internen Sicht
durchläuft dieselbe Pipeline.

### 1. Kandidaten aus mehreren Quellen

Weil nur rund 20 % der Einkäufe mehr als ein Produkt enthalten, reicht eine einzelne Methode nicht aus. Die Engine
sammelt deshalb pro Anfrage einige hundert Kandidaten aus diesen Quellen:

| Quelle | Idee |
|---|---|
| **Unterkategorie-Regeln (Apriori)** | Assoziationsregeln auf Ebene der Unterkategorien („Jeans → Gürtel“), bewertet über Support, Confidence und Lift |
| **Item-to-Item Collaborative Filtering** | Kosinus-Ähnlichkeit zwischen Produkten über die gesamte Kaufhistorie der Kunden |
| **Sequenz** | Markov-Kette: Welche Unterkategorie wird nach dem letzten Kauf typischerweise als Nächstes gekauft? |
| **Content** | Ähnlichkeit der Produktbeschreibungen (TF-IDF) innerhalb derselben Kategorie |
| **Segment** | Bestseller je Kundengruppe (Naive Bayes über Geschlecht, Altersgruppe, Land) |
| **Bestseller / Kampagnen** | Aktuell beliebte Artikel und Artikel aus laufenden Rabattaktionen |
| **Kinder-Regel** | Wer schon Kinderartikel gekauft hat, bekommt Kinderkleidung als Kandidaten (Regel aus dem Projektplan) |
| **Push-Liste** | Artikel, die das Category Management bewerben möchte |

### 2. Relevanz: Kaufwahrscheinlichkeit

Eine **logistische Regression** (in numpy umgesetzt) schätzt für jeden Kandidaten, wie wahrscheinlich der Kunde ihn in den
nächsten 30 Tagen kauft. Grundlage sind 11 Merkmale, unter anderem die Signale aus Schritt 1, Popularität, Preis,
laufender Rabatt und die Verfügbarkeit der üblichen Größe des Kunden.

- **Training:** 8.000 Kunden, Historie bis 01.11.2024, Label = Käufe in den folgenden 30 Tagen.
- **Stärkste Gewichte:** Popularität (+4,05), Collaborative Filtering (+0,29), Content (+0,19), Unterkategorie-Regel (+0,12).

### 3. Retourenwahrscheinlichkeit

Eine zweite logistische Regression schätzt je Artikel, ob er zurückgegeben wird. Merkmale sind Unterkategorie, Preis und
Rabatt.

- **Methodik:** Weil Retouren selten sind (≈ 5,3 %), werden die Klassen im Training gewichtet. Anschließend werden die
  Wahrscheinlichkeiten kalibriert (Platt-Skalierung, vgl. King & Zeng 2001).
- **Ergebnis:** Im synthetischen Datensatz unterscheiden sich die Retourenquoten kaum. Das Modell sagt deshalb für fast
  alle Artikel 5,25–5,38 % voraus.

### 4. Score mit Profitgewichtung λ

In Anlehnung an profitorientierte Empfehlungssysteme (Jannach & Adomavicius 2017) erhält jeder Kandidat den Score

```
Score = Relevanz × (1 − P(Retoure)) × (Deckungsbeitrag / Median-Deckungsbeitrag)^λ
```

- **Deckungsbeitrag (DB)** = Verkaufspreis nach laufender Rabattaktion − Produktionskosten.
- **λ = 0** ordnet nur nach Relevanz.
- **λ = 1** ordnet nach dem erwarteten Deckungsbeitrag (Relevanz × (1 − P(Retoure)) × DB), also genau der Formel aus dem
  Projektplan.
- **Standard λ = 0,25:** Das war der beste Kompromiss in der Offline-Evaluation, siehe unten.
- **Steuerung:** Das Category Management stellt λ in der internen Sicht ein. λ ist auf 1 begrenzt und wird dort offengelegt.
- **Warenkörbe mit negativem Deckungsbeitrag**, z. B. durch stark reduzierte Artikel, erhalten automatisch das maximale λ.
  Dann werden margenstarke Produkte bevorzugt.

### 5. Regeln, die das Modell nicht übersteuern kann

**Feste Regeln.** Sie gelten auch für die Baselines:
- Nichts, was der Kunde schon gekauft hat oder im Warenkorb liegt.
- Nichts von der Sperrliste.
- Nur Artikel, die in der üblichen Größe des Kunden verfügbar sind.

**Fachliche Regeln:**
- Komplemente statt Substitute: keine Artikel aus derselben Unterkategorie wie im Warenkorb.
- Nur Artikel mit positivem Deckungsbeitrag.
- Höchstens 2 Empfehlungen je Unterkategorie.
- Push-Artikel belegen höchstens einen der fünf Plätze.

**Annahmen des Prototyps:** Der Bestand ist unbegrenzt, Lieferfenster werden nicht betrachtet. Der Datensatz enthält
weder Bestände noch Lieferzeiten.

### 6. Ausgabe und Begründung

Jede Empfehlung erhält eine kurze **Begründung**. Sie nennt das Signal, das den Artikel am stärksten von den übrigen
Kandidaten abhebt, z. B. „Kunden mit ähnlichen Käufen kauften auch“, „Ähnlicher Stil“ oder „Kinderartikel gekauft →
Kinderkleidung“.

Auf der Website erscheinen die Empfehlungen so:

| Platzierung | Ausgabe |
|---|---|
| **Produktseite** | Top 5: 2 als „Frequently bought together“, 3 als „Customers also bought“ |
| **Warenkorb** | Top 5 für genau diesen Warenkorb („Complete the look“) |
| **Startseite (angemeldet)** | 12 persönliche Empfehlungen („Picked for you“) |
| **Startseite (Gast mit Land)** | Beliebt im Land des Gastes („Popular near you“) |

- **Kennzeichnung:** Kunden sehen das Label „AI pick“ und die Begründung, aber keine wirtschaftlichen Details.
- **Interne Sicht:** Sie zeigt zusätzlich Relevanz, Retourenwahrscheinlichkeit, Deckungsbeitrag, DB-Klasse
  (niedrig/mittel/hoch), erwarteten DB, Score, Quellen und den Regelstatus jedes Kandidaten.

### Baselines

Die Baselines aus dem Canvas laufen durch dieselben festen Regeln:

1. **Top-Seller:** statische Liste nach Absatz der letzten 30 Tage, für alle Warenkörbe gleich. Sie ist auch Variante A
   im A/B-Test der Website.
2. **Apriori:** die Unterkategorien mit der höchsten Confidence zum Warenkorb, daraus jeweils der meistverkaufte Artikel.

---

## Evaluation

Die Offline-Evaluation nutzt einen Zeit-Split: Historie bis 01.02.2025, Label = Käufe in den folgenden 30 Tagen. Alle
Strategien wurden auf dieselben 10.000 Testkunden mit jeweils 5 Empfehlungen angewendet.

| Strategie | Hit-Rate@5 | Precision@5 | Katalogabdeckung | Erw. DB je Warenkorb | Real. DB je 1.000 Empf. | Regelverstöße |
|---|---|---|---|---|---|---|
| Top-Seller 30 Tage (Baseline) | 0,280 % | 0,056 % | 0,13 % | 0,255 $ | 30,11 $ | 0 % |
| Apriori Unterkategorien (Baseline) | 0,250 % | 0,050 % | 0,17 % | 0,137 $ | 17,02 $ | 0 % |
| **KI-System (λ = 0,25)** | **0,320 %** | **0,064 %** | **10,76 %** | **0,476 $ (+87 %)** | **37,64 $** | **0 %** |

- **Erfolgskriterium aus dem Canvas:** mindestens 10 % mehr erwarteter DB bei höchstens 5 % geringerer Hit-Rate. Mit
  +87 % DB und +14 % Hit-Rate ist es erfüllt.
- **Trade-off-Kurve:** Mit steigendem λ steigt der erwartete DB (0,39 $ bei λ = 0 bis 0,54 $ bei λ = 1), die Hit-Rate
  sinkt tendenziell. Die interne Sicht zeigt die Kurve im Shop-Monitor.
- **Einordnung:** Die Hit-Raten beruhen auf nur rund 25–35 Treffern je Strategie. Unterschiede in der Hit-Rate sind
  deshalb statistisch kaum belastbar.
- **Grenzen der Offline-Evaluation:** Sie misst die Übereinstimmung mit historischen Filialkäufen, keinen kausalen
  Effekt. Ob Empfehlungen zusätzliche Käufe auslösen, kann erst ein A/B-Test mit realen Kunden zeigen. Der Shop enthält
  dafür ein simuliertes A/B-Setup.

---

## Installation und Start

### Voraussetzungen

- **Python:** getestet mit Python 3.13, numpy 2.5 und pandas 3.0. Tkinter ist in der Standard-Installation von Python
  für Windows enthalten.
- **Pakete:** `pip install numpy pandas`
- **Rechner:** mehrere GB Arbeitsspeicher, weil die Transaktionsdatei rund 800 MB groß ist.

### 1. Datensatz bereitstellen

Den Datensatz [Global Fashion Retail Sales](https://www.kaggle.com/datasets/ricgomes/global-fashion-retail-stores-dataset)
von Kaggle herunterladen und die sechs CSV-Dateien in den Ordner `Global Fashion/` im Projektverzeichnis legen:

```
Global Fashion/
├── customers.csv
├── discounts.csv
├── employees.csv
├── products.csv
├── stores.csv
└── transactions.csv
```

### 2. Engine einmalig trainieren und evaluieren

```
python empfehlungen.py
```

Der Lauf dauert beim ersten Mal mehrere Minuten. Er erledigt nacheinander:
1. Zwischenspeicher (Cache) anlegen.
2. Retourenmodell und Relevanzmodell trainieren.
3. Offline-Evaluation rechnen.
4. Alles im Ordner `Global Fashion/engine/` speichern.

Danach starten Website und interne Sicht in wenigen Sekunden.

### 3. Website (Kundensicht) starten

```
python shop_server.py
```

Dann im Browser **http://localhost:8000** öffnen. Beendet wird der Server mit `Strg + C`.

`index.html` lässt sich auch direkt als Datei öffnen. Der Shop funktioniert dann, aber ohne Empfehlungen und ohne
Anmeldung, weil diese vom Server kommen.

**Für die Vorführung:**
- **Projekthinweis:** Beim Öffnen erscheint zuerst der Hinweis, dass es sich um ein Hochschulprojekt handelt. Danach
  folgt das Einwilligungs-Banner. Nur mit „Accept“ werden Klicks für den A/B-Test gezählt.
- **Anmelden:** Über **Sign in** einen der angezeigten Demo-Kunden wählen oder eine Kundennummer aus dem Datensatz
  eingeben. Alternativ als Gast ein Land wählen.
- **Varianten:** Mit `http://localhost:8000/?variant=B` sieht man das KI-System, mit `?variant=A` die Top-Seller-Baseline.
  Ohne Parameter wird jeder Besucher per Zufall einer Variante zugeteilt.
- **Empfehlungen ausprobieren:** Ein Produkt öffnen, um die Empfehlungen der Produktseite zu sehen. Etwas in den
  Warenkorb legen, um die Warenkorb-Empfehlungen zu sehen. Eine Bestellung abschließen: Sie wird gespeichert und fließt
  in die Kaufhistorie ein.
- **Datenschutz:** Unter **Privacy settings** (Footer) lassen sich die Einwilligung widerrufen und die
  Personalisierung abschalten.

### 4. Interne Sicht starten

```
python produkte_ui.py
```

Beim ersten Start werden zusätzlich die Apriori-Regeln auf Produktebene und das Klassifikationsmodell berechnet und
zwischengespeichert. Das dauert einmalig etwas länger. Website und interne Sicht können gleichzeitig laufen.

| Bereich | Inhalt |
|---|---|
| **Apriori / Klassifikation / Kombiniert** | Explorative Analysen: Produktpaare, wahrscheinlichste Produkte je Kundenprofil, Kombination aus beidem. Jedes Produkt lässt sich aufklappen, um seine Käufer zu sehen. Ein Klick auf einen Käufer öffnet dessen Kaufhistorie (inklusive Web-Shop-Bestellungen) |
| **Engine: Produktseite / Engine: Kunde** | Alle Kandidaten der Engine für ein Produkt bzw. einen Kunden: Relevanz, P(Retoure), DB, DB-Klasse, erwarteter DB, Score, Status (empfohlen oder welche Regel gegriffen hat), Begründung, Quellen. Dazu eine Vorschau der Follow-up-E-Mail |
| **Baseline vs. KI** | Test-Warenkorb zusammenstellen; die Top 5 von Top-Seller, Apriori und KI-System erscheinen nebeneinander, mit erwartetem DB und Uplift |
| **Category Management** | λ einstellen und Sperr- und Push-Liste pflegen. Änderungen gelten sofort auch für die Website |
| **Shop-Monitor** | Offline-Evaluation, Gewichte des Relevanzmodells, Erfolgskriterium, Trade-off-Kurve über λ, A/B-Test der Website (CTR, Attach-Rate, Umsatz je Besucher), Kennzahlen je Platzierung, letzte Ereignisse |

---

## Datenschutz und Transparenz im Prototyp

- **Tracking:** Klicks, Ansichten, Warenkorb-Aktionen und Bestellungen werden nur nach Einwilligung erfasst
  (§ 25 TDDDG).
- **Widerspruch:** Kunden können der Personalisierung widersprechen (Art. 21 DSGVO) und sehen dann dieselben Empfehlungen
  wie ein Gast.
- **Kennzeichnung:** KI-Empfehlungen sind als „AI pick“ markiert und begründet. Preise werden durch das System nicht
  verändert.
- **Keine Umsätze für Kunden:** Die Website zeigt keine Umsatzzahlen, auch nicht in den ausgelieferten Daten. Umsätze
  und Deckungsbeiträge sind nur in der internen Sicht sichtbar.
- **Lokale Speicherung:** Alle Daten der Website liegen lokal in `Global Fashion/shop.db`. Diese Datei kann jederzeit
  gelöscht werden, um den A/B-Test zurückzusetzen.

## Grenzen

- **Synthetische Daten:** Alter, Geschlecht und Land verändern das Kaufverhalten kaum. Retourenquoten und Regeln
  unterscheiden sich wenig (höchster Lift der Unterkategorie-Regeln ≈ 1,04). Alle Ergebnisse zeigen nur, wie das System
  unter diesen Annahmen funktioniert.
- **Filialdaten statt Online-Daten:** Echte Warenkörbe, Klicks, Bestände und Lieferfenster fehlen und sind im Prototyp
  vereinfacht angenommen.
- **Nicht umgesetzt:** Clustering mit k-Prototypes und Cramér's V sowie der automatische Rückfall auf die Baseline bei
  Auffälligkeiten (siehe Projektplan) sind nicht umgesetzt. Die Segmente nutzen stattdessen Naive Bayes.
