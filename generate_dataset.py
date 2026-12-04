"""Synthetic data for this project. Fixed seed, so it reproduces exactly.
Replace the example table with data shaped to the company's public facts (cite them in comments)."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
DATA = Path(__file__).parent / "data"


def generate(rows: int = 1000) -> Path:
    rng = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    out = DATA / "orders.csv"
    start = date(2026, 9, 1)
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["order_id", "order_date", "city", "amount"])
        for i in range(1, rows + 1):
            w.writerow([i, start + timedelta(days=rng.randrange(30)), rng.choice(["Delhi", "Mumbai", "Bengaluru"]), round(rng.uniform(80, 1500), 2)])
    return out


if __name__ == "__main__":
    print(f"wrote {generate()}")
