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


def parse_listings(data: dict) -> list[dict]:
    listings = []
    for row in data["listings"]:
        if type(row["price"]) is not int or row["price"] < 0:
            raise ValueError("Invalid marketplace price")
        for key in ("name", "creator_label", "type", "description"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError(f"Invalid marketplace {key}")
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
        if not isinstance(data["listings"], list) or any(
            not isinstance(row, dict)
            or not {"agent", "name", "price", "creator", "description"} <= row.keys()
            for row in data["listings"]
        ):
            raise ValueError("Invalid marketplace snapshot")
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
    listings = parse_listings(fetcher())
    return {"fetched_at": datetime.now(UTC).isoformat(), "source": SOURCE, "listings": listings}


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
