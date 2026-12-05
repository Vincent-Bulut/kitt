"""Scrape PEA-eligible ETFs from https://live.euronext.com/fr/products/etfs/list.

The list page is rendered client-side by DataTables. Its rows come from a
JSON endpoint (``drupalSettings.jsongateway``) that accepts the same filters
as the page sidebar; ``args[pea]=Yes`` returns only PEA-eligible ETFs.
"""

import csv
import html
import io
import json
import re
import time
from dataclasses import asdict, dataclass, fields

import requests

BASE_URL = "https://live.euronext.com"
DEFAULT_ETF_LIST_URL = f"{BASE_URL}/fr/products/etfs/list"
#: Rows requested per call to the Euronext JSON gateway.
PAGE_SIZE = 100

#: Browser-like headers, since Euronext rejects requests without a user agent.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}


@dataclass
class PeaEtf:
    """One Euronext listing of a PEA-eligible ETF.

    Attributes:
        name: Fund name.
        isin: ISIN (upper case).
        symbol: Euronext trading symbol (not necessarily the Yahoo ticker).
        mic: Market identifier code of the venue, e.g. ``XPAR``.
        market: Venue name, e.g. ``Euronext Paris``.
        currency: Trading currency, ``None`` when no price is displayed.
        last_price: Last traded price.
        last_trade: Time of the last trade, as displayed.
        url: Market-information page of the listing.
    """

    name: str
    isin: str
    symbol: str
    mic: str
    market: str
    currency: str | None
    last_price: float | None
    last_trade: str
    url: str


def strip_tags(value: str) -> str:
    """Remove HTML tags, unescape entities and collapse whitespace."""
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def parse_number(value: str) -> float | None:
    """Parse a French-formatted number such as ``'1 234,56'``.

    Regular, non-breaking and narrow non-breaking spaces are ignored as thousands separators.

    Returns:
        The number, or ``None`` if ``value`` is not numeric (e.g. ``'-'``).
    """
    cleaned = re.sub(r"[\s  ]", "", value).replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def discover_gateway_url(session: requests.Session, list_url: str) -> str:
    """Find the URL of the JSON endpoint that feeds the ETF list page.

    Args:
        session: HTTP session (keeps Euronext cookies between calls).
        list_url: URL of the ETF list page.

    Returns:
        Absolute URL of the ``jsongateway`` declared in the page's ``drupalSettings``.

    Raises:
        RuntimeError: If the page layout changed and the setting cannot be found.
        requests.HTTPError: On a non-2xx response.
    """
    response = session.get(list_url, timeout=30)
    response.raise_for_status()

    match = re.search(
        r'data-drupal-selector="drupal-settings-json"[^>]*>(.*?)</script>',
        response.text,
        flags=re.S,
    )
    if not match:
        raise RuntimeError("drupalSettings JSON not found on the list page.")

    gateway = json.loads(match.group(1)).get("jsongateway")
    if not gateway:
        raise RuntimeError("'jsongateway' missing from drupalSettings.")

    return BASE_URL + gateway


def fetch_page(session: requests.Session, gateway_url: str, referer: str, start: int, length: int) -> dict:
    """Fetch one page of PEA-eligible ETFs from the DataTables JSON gateway.

    Args:
        session: HTTP session.
        gateway_url: URL returned by :func:`discover_gateway_url`.
        referer: The list page URL (Euronext checks the ``Referer``).
        start: Offset of the first row.
        length: Number of rows.

    Returns:
        The DataTables payload: ``aaData`` (rows as lists of HTML cells) and
        ``iTotalDisplayRecords`` (total number of rows).
    """
    payload = {
        "draw": 1,
        "start": start,
        "length": length,
        "iDisplayStart": start,
        "iDisplayLength": length,
        "args[pea]": "Yes",
    }
    response = session.post(
        gateway_url,
        data=payload,
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": referer},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def parse_row(row: list[str]) -> PeaEtf | None:
    """Parse one DataTables row into a :class:`PeaEtf`.

    Columns: name/link, symbol, market, bid/ask, last price, % change, last trade time.
    ISIN and MIC are read from the product link (``/product/etfs/<ISIN>-<MIC>``).

    Returns:
        The listing, or ``None`` if the row has no recognisable product link.
    """
    link = re.search(r'href="([^"]+)"', row[0])
    if not link:
        return None

    href = link.group(1)
    isin_mic = re.search(r"/product/etfs/([A-Z0-9]{12})-([A-Z0-9]+)", href, flags=re.I)
    if not isin_mic:
        return None

    market_title = re.search(r'title="([^"]+)"', row[2])
    price_text = strip_tags(row[4])
    price_match = re.match(r"([A-Z]{3})\s+(.+)", price_text)

    return PeaEtf(
        name=strip_tags(row[0]),
        isin=isin_mic.group(1).upper(),
        symbol=strip_tags(row[1]),
        mic=isin_mic.group(2).upper(),
        market=html.unescape(market_title.group(1)) if market_title else strip_tags(row[2]),
        currency=price_match.group(1) if price_match else None,
        last_price=parse_number(price_match.group(2)) if price_match else None,
        last_trade=strip_tags(row[6]) if len(row) > 6 else "",
        url=f"{BASE_URL}{href}/market-information",
    )


def scrape_pea_etfs(list_url: str = DEFAULT_ETF_LIST_URL, delay_seconds: float = 0.5) -> list[PeaEtf]:
    """Scrape every PEA-eligible ETF listing from Euronext.

    Pages through the JSON gateway :data:`PAGE_SIZE` rows at a time, pausing
    ``delay_seconds`` between calls to stay polite.

    Args:
        list_url: URL of the Euronext ETF list page.
        delay_seconds: Pause between two page requests.

    Returns:
        One :class:`PeaEtf` per listing (an ETF traded on several venues appears once per venue).

    Raises:
        requests.RequestException: On network errors or non-2xx responses.
        RuntimeError: If the page layout is not recognised.
    """
    session = requests.Session()
    session.headers.update(HEADERS)

    gateway_url = discover_gateway_url(session, list_url)

    results: list[PeaEtf] = []
    start = 0
    total = None

    while total is None or start < total:
        data = fetch_page(session, gateway_url, list_url, start, PAGE_SIZE)
        total = int(data.get("iTotalDisplayRecords", 0))
        rows = data.get("aaData", [])
        if not rows:
            break

        results.extend(etf for etf in map(parse_row, rows) if etf is not None)
        start += len(rows)
        if start < total:
            time.sleep(delay_seconds)

    return results


def to_csv(rows: list[PeaEtf]) -> str:
    """Serialise listings to CSV, one column per :class:`PeaEtf` field, with a header row."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=[f.name for f in fields(PeaEtf)])
    writer.writeheader()
    writer.writerows(asdict(row) for row in rows)
    return buffer.getvalue()


def find_new_isins(rows: list[PeaEtf], known_isins: set[str]) -> list[dict]:
    """Return one entry per ISIN absent from ``known_isins``.

    An ETF can be listed on several Euronext venues; its listings are merged
    so each ISIN appears once, with all its symbols and markets.
    """
    by_isin: dict[str, dict] = {}
    for etf in rows:
        if etf.isin in known_isins:
            continue
        entry = by_isin.get(etf.isin)
        if entry is None:
            entry = by_isin[etf.isin] = {**asdict(etf), "symbols": [], "markets": []}
        if etf.symbol and etf.symbol not in entry["symbols"]:
            entry["symbols"].append(etf.symbol)
        if etf.market and etf.market not in entry["markets"]:
            entry["markets"].append(etf.market)

    return sorted(by_isin.values(), key=lambda e: e["name"].lower())
