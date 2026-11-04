import os
import kagglehub
import pandas as pd

pd.set_option("display.max_columns", None)
pd.set_option("display.width", None)

# Ganzes Dataset herunterladen (bzw. aus dem Cache holen)
path = kagglehub.dataset_download("ricgomes/global-fashion-retail-stores-dataset")

# Alle Dateien einlesen
customers    = pd.read_csv(os.path.join(path, "customers.csv"))
discounts    = pd.read_csv(os.path.join(path, "discounts.csv"))
employees    = pd.read_csv(os.path.join(path, "employees.csv"))
products     = pd.read_csv(os.path.join(path, "products.csv"))
stores       = pd.read_csv(os.path.join(path, "stores.csv"))
transactions = pd.read_csv(os.path.join(path, "transactions.csv"))

#Hier eigene Abfragen:
germany = customers[customers["Country"] == "Deutschland"]
print(germany.head(5))