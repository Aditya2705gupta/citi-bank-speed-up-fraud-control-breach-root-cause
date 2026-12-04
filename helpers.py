"""Loads data/*.csv into this project's own schema on Neon Postgres and runs the named queries in
sql/queries.sql. A query starts with a line `-- name: <query_name>`.
DATABASE_URL comes from the environment or .env (a Neon connection string)."""
import os
import re
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

ROOT = Path(__file__).parent
SCHEMA = re.sub(r"\W", "_", ROOT.name.lower())  # one schema per project, named after its folder


def _env() -> str:
    for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else []:
        key, _, value = line.partition("=")
        if key.strip() and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is not set. Put the Neon connection string in .env.")
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def engine():
    return create_engine(_env())


def load(eng=None) -> list[str]:
    """Replace this project's tables with the CSVs in data/."""
    eng = eng or engine()
    tables = []
    with eng.begin() as con:
        con.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
        for path in sorted((ROOT / "data").glob("*.csv")):
            pd.read_csv(path).to_sql(path.stem, con, schema=SCHEMA, if_exists="replace", index=False)
            tables.append(path.stem)
    return tables


def queries() -> dict[str, str]:
    parts = re.split(r"^-- name:\s*(\S+)\s*$", (ROOT / "sql" / "queries.sql").read_text(), flags=re.M)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}


def run(name: str, eng=None) -> pd.DataFrame:
    # SET LOCAL lasts one transaction, which is what Neon's pooled connections keep.
    with (eng or engine()).begin() as con:
        con.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        return pd.read_sql(text(queries()[name]), con)


if __name__ == "__main__":
    eng = engine()
    print("loaded:", ", ".join(load(eng)))
    for name in queries():
        print(f"{name}: {len(run(name, eng))} rows")
