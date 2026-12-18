"""Refresh Scout's local snapshot from the public SUBLET catalog."""

import argparse
import json
import logging
import re
import ssl
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

SOURCE = "https://hackathons.crewbasecollective.com/api/marketplace/catalog?type=&search="
LISTINGS = Path(__file__).with_name("listings.json")
RUNTIME = Path("out/scout/listings.json")
ADDRESS = re.compile(r"\bagent1[a-z0-9]{59}\b")


def valid_price(price):
    return type(price) is int and price >= 0


def _valid_listing(row, *, public=False):
    if not isinstance(row, dict) or not valid_price(row.get("price")):
        return False
    fields = ("creator_label", "type") if public else ("creator",)
    if not all(
        isinstance(row.get(key), str) and row[key].strip()
        for key in ("name", "description", *fields)
    ):
        return False
    return public or (
        "agent" in row
        and (row["agent"] is None or isinstance(row["agent"], str) and row["agent"].strip())
    )


def parse_listings(data: dict) -> list[dict]:
    listings = []
    for row in data["listings"]:
        if not _valid_listing(row, public=True):
            continue
        address = ADDRESS.search(row["description"])
        listings.append(
            {
                "name": row["name"],
                "creator": row["creator_label"],
                "price": row["price"],
                "type": row["type"],
                "description": row["description"],
                "agent": address[0] if address else None,
                "url": row.get("public_url") or None,
            }
        )
    if not listings:
        raise ValueError("Empty catalog, keeping previous snapshot")
    return listings


def save_json(path: Path, data: dict) -> None:
    """Readers should always see a complete file, even during a refresh."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    Path(f.name).replace(path)


def load_snapshot(committed: Path) -> dict:
    def read(path):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data["listings"]
        if not isinstance(rows, list):
            raise TypeError("Invalid marketplace snapshot")
        data["listings"] = [row for row in rows if _valid_listing(row)]
        if len(data["listings"]) != len(rows):
            data["skipped"] = True
        if "fetched_at" not in data:
            data["fetched_at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        return data, datetime.fromisoformat(data["fetched_at"]).astimezone()

    snapshot, fetched = read(committed)
    try:
        saved, refreshed = read(RUNTIME)
        if refreshed > fetched and saved["listings"]:
            return saved
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError) as error:
        logging.getLogger(__name__).warning("Ignoring invalid runtime snapshot: %s", error)
    return snapshot


def fetch() -> dict:
    url = urlsplit(SOURCE)
    context = ssl.create_default_context()
    # Some macOS Python installs have no default OpenSSL CA bundle.
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    connection = HTTPSConnection(url.hostname, timeout=10, context=context)
    try:
        connection.request(
            "GET", f"{url.path}?{url.query}", headers={"User-Agent": "MarketplaceReader/1.0"}
        )
        response = connection.getresponse()
        if response.status != 200:
            raise OSError(f"Marketplace returned HTTP {response.status}")
        return json.load(response)
    finally:
        connection.close()


def fetch_snapshot(fetcher) -> dict:
    data = fetcher()
    listings = parse_listings(data)
    snapshot = {"fetched_at": datetime.now(UTC).isoformat(), "source": SOURCE, "listings": listings}
    if len(listings) != len(data["listings"]):
        snapshot["skipped"] = True
    return snapshot


def refresh() -> int:
    """Only the explicit CLI refresh updates the committed snapshot."""
    snapshot = fetch_snapshot(fetch)
    save_json(LISTINGS, snapshot)
    return len(snapshot["listings"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["refresh"])
    parser.parse_args()
    try:
        print(f"Saved {refresh()} listings to {LISTINGS}")
    except (OSError, ValueError, KeyError, TypeError, HTTPException) as error:
        parser.exit(1, f"Cannot refresh public catalog: {error}\n")
