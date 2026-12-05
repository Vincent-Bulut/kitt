"""Asset referential endpoints (``/referential``).

* ``/referential/assets`` lists the ``assets`` table;
* ``/referential/upload-excel`` upserts it from an Excel file (template: one row per
  instrument, a ``symbol`` column plus any of the :class:`~backend.api.model.Assets` columns);
* ``/referential/pea/*`` scrapes the PEA-eligible ETFs listed on Euronext
  (see :mod:`backend.api.pea`).
"""

import logging
from io import BytesIO

import numpy as np
import pandas as pd
import requests
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api import model
from backend.api.database import get_db
from backend.api.pea import find_new_isins, scrape_pea_etfs, to_csv

router = APIRouter(prefix='/referential', tags=['REFERENTIAL'])

log = logging.getLogger(__name__)

#: Maximum size of an uploaded Excel file (nginx caps request bodies at 12 MB).
MAX_UPLOAD_BYTES = 10_000_000


@router.get("/")
def say_hello():
    """Smoke-test endpoint of the referential router."""
    return "Hello Referential!"


@router.get("/pea/download")
def download_pea_etfs():
    """Scrape the PEA-eligible ETFs listed on Euronext and return them as a CSV file.

    One row per listing (an ETF listed on several venues appears several times). The file
    is UTF-8 with a BOM so that Excel opens accents correctly. 502 if Euronext fails.
    """
    try:
        etfs = scrape_pea_etfs()
    except (requests.RequestException, RuntimeError, ValueError) as e:
        raise HTTPException(status_code=502, detail=f"Euronext scraping failed: {e}") from e

    return Response(
        content=to_csv(etfs).encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pea.csv"'},
    )


@router.get("/pea/new-isins")
def check_new_pea_isins(db: Session = Depends(get_db)):
    """List the PEA-eligible ETFs on Euronext whose ISIN is missing from the ``assets`` table.

    Listings of the same ISIN are merged (see :func:`backend.api.pea.find_new_isins`).
    The response also gives the number of scraped and known ISINs. 502 if Euronext fails.
    """
    try:
        etfs = scrape_pea_etfs()
    except (requests.RequestException, RuntimeError, ValueError) as e:
        raise HTTPException(status_code=502, detail=f"Euronext scraping failed: {e}") from e

    known_isins = {isin.strip().upper() for (isin,) in db.query(model.Assets.isin).all() if isin}

    new_etfs = find_new_isins(etfs, known_isins)

    return {
        "scraped_isins": len({etf.isin for etf in etfs}),
        "known_isins": len(known_isins),
        "new_count": len(new_etfs),
        "new_etfs": new_etfs,
    }


@router.get("/assets")
def list_assets(db: Session = Depends(get_db)):
    """Return every row of the ``assets`` table."""
    return db.query(model.Assets).all()

@router.post("/upload-excel")
def upload_referential_excel(
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
):
    """Insert or update assets from an Excel file (``.xlsx`` / ``.xls``, at most 10 MB).

    Column names are case-insensitive; ``symbol`` is required, the other recognised
    columns are those of :class:`~backend.api.model.Assets` and unknown columns are
    ignored. Rows are upserted on ``symbol`` (PostgreSQL ``INSERT ... ON CONFLICT DO
    UPDATE``); an empty cell never overwrites an existing value. When a symbol appears on
    several rows, the last one is used.

    Errors: 400 (wrong extension, empty or unreadable file, no ``symbol`` column),
    413 (file too large).
    """
    filename = (file.filename or "").lower()
    if not (filename.endswith(".xlsx") or filename.endswith(".xls")):
        raise HTTPException(status_code=400, detail="Please upload an Excel file (.xlsx/.xls).")

    # Read at most one byte more than the limit, so oversized uploads are rejected without loading them
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File too large (max {MAX_UPLOAD_BYTES // 1_000_000} MB).")
    if not content:
        raise HTTPException(status_code=400, detail="Empty file.")

    try:
        df = pd.read_excel(BytesIO(content))
    except Exception as e:  # openpyxl raises many different exception types on malformed files
        log.warning("invalid Excel upload %r: %s", file.filename, e)
        raise HTTPException(status_code=400, detail="Invalid or unreadable Excel file.") from e

    df.columns = [c.strip().lower() for c in df.columns]

    if "symbol" not in df.columns:
        raise HTTPException(status_code=400, detail="Missing required column: 'symbol'.")

    df["symbol"] = df["symbol"].astype(str).str.strip()
    df = df[df["symbol"].notna() & (df["symbol"] != "")].copy()
    # One row per symbol (the last one wins): PostgreSQL rejects an upsert that touches the
    # same row twice. Sorting makes concurrent uploads lock rows in the same order, so two
    # overlapping uploads wait for each other instead of deadlocking.
    df = df.drop_duplicates(subset="symbol", keep="last").sort_values("symbol")

    if df.empty:
        return {"inserted_or_updated": 0, "message": "No valid rows (empty or missing symbol)."}

    allowed_cols = {
        "isin", "symbol", "name", "currency",
        "fees", "asset_class", "geo_focus",
        "asset_category_lv1", "asset_category_lv2", "asset_category_lv3", "asset_category_lv4"
    }
    present_cols = [c for c in df.columns if c in allowed_cols]
    if "symbol" not in present_cols:
        present_cols = ["symbol", *present_cols]

    # fees: cast to float
    if "fees" in df.columns:
        df["fees"] = pd.to_numeric(df["fees"], errors="coerce")

    # NaN/Inf -> None (otherwise NaN reaches the DB and breaks JSON)
    df = df.replace([np.nan, np.inf, -np.inf], None)

    payload = df[present_cols].to_dict(orient="records")

    try:
        stmt = insert(model.Assets).values(payload)

        # Do not overwrite existing values with NULL when the Excel cell is empty
        update_cols = {
            c: func.coalesce(getattr(stmt.excluded, c), getattr(model.Assets, c))
            for c in present_cols
            if c != "symbol"
        }

        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol"],
            set_=update_cols,
        )

        result = db.execute(stmt)
        db.commit()

        return {"inserted_or_updated": int(result.rowcount or len(payload)), "rows_in_file": len(payload)}

    except SQLAlchemyError:
        db.rollback()
        raise
