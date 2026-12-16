"""Load a repeatable random sample of the January 2016 Kaggle yellow taxi file."""
from pathlib import Path
import random
from urllib.request import urlretrieve

import pandas as pd
from dotenv import dotenv_values
from pymongo import MongoClient

URL = "https://api.kaggle.com/v1/datasets/download/elemento/nyc-yellow-taxi-trip-data/yellow_tripdata_2016-01.csv"
TOTAL_ROWS = 10_906_858
SAMPLE_ROWS = 1_000_000

# Short keys
FIELDS = {
    "VendorID": "vid", "tpep_pickup_datetime": "pu", "tpep_dropoff_datetime": "do",
    "passenger_count": "pax", "trip_distance": "mi", "pickup_longitude": "px",
    "pickup_latitude": "py", "RatecodeID": "rate", "store_and_fwd_flag": "fwd",
    "dropoff_longitude": "dx", "dropoff_latitude": "dy", "payment_type": "pay",
    "fare_amount": "fare", "extra": "ex", "mta_tax": "tax", "tip_amount": "tip",
    "tolls_amount": "toll", "improvement_surcharge": "imp", "total_amount": "tot"
}


def read_sample():
    archive = Path(__file__).parent / ".local" / "yellow_2016_01.zip"
    if not archive.exists():
        archive.parent.mkdir(exist_ok=True)
        urlretrieve(URL, archive)

    # Choose one million different row numbers. Keep line zero for the header.
    rows = range(1, TOTAL_ROWS + 1)
    selected = set(random.Random(42).sample(rows, SAMPLE_ROWS))
    data = pd.read_csv(archive, skiprows=lambda row: row != 0 and row not in selected)
    if list(data.columns) != list(FIELDS) or len(data) != SAMPLE_ROWS:
        raise ValueError("Check the January 2016 Kaggle file.")

    data = data.rename(columns=FIELDS)
    data["pu"] = pd.to_datetime(data["pu"])
    data["do"] = pd.to_datetime(data["do"])

    missing = data.isna().sum().sum()
    duplicates = data.duplicated().sum()
    print("Missing values:", missing, "Duplicate rows:", duplicates)
    if missing or duplicates:
        raise ValueError("Check the sample before uploading.")

    # The CSV is read in order, so the sorted row numbers match the trips.
    data["_id"] = sorted(selected)
    return data


def load_bronze(db):
    bronze = db.yellow_bronze
    count = bronze.count_documents({})
    if count == SAMPLE_ROWS:
        print("Atlas already has 1,000,000 trips. Skipping upload.")
        return

    data = read_sample()
    if count > 0:
        # Skip the rows already uploaded if a previous run stopped early.
        saved = {row["_id"] for row in bronze.find({}, {"_id": 1})}
        if not saved.issubset(data["_id"]):
            raise ValueError("Unexpected records in yellow_bronze. Check Atlas.")
        data = data[~data["_id"].isin(saved)]

    batch_size = 10_000
    for start in range(0, len(data), batch_size):
        batch = data.iloc[start:start + batch_size]
        bronze.insert_many(batch.to_dict("records"))
        count += len(batch)
        print(f"Saved {count:,} trips")


if __name__ == "__main__":
    uri = dotenv_values(Path(__file__).with_name(".env"))["MONGODB_URI"]
    with MongoClient(uri) as client:
        load_bronze(client.taxi_class_project)

