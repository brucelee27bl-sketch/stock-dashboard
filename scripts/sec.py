"""Small, polite SEC EDGAR client (stdlib only).

SEC rules: send a User-Agent with a name + contact email, stay under 10 requests/second.
The email is never stored in code: it is read from the SEC_EMAIL environment variable
(GitHub Actions secret) or from a local git-ignored `.env` file.
"""
from __future__ import annotations

import gzip
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_INTERVAL = 0.15  # seconds between requests (~6-7 req/s, safely under SEC's 10/s)
_last_request = 0.0


def _load_email() -> str:
    email = os.environ.get("SEC_EMAIL", "").strip()
    if not email:
        env_file = ROOT / ".env"
        if env_file.exists():
            raw = env_file.read_bytes()
            # PowerShell's `>` may write UTF-16; handle that as well as UTF-8 (+BOM).
            text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
            for line in text.splitlines():
                key, _, value = line.partition("=")
                if key.strip() == "SEC_EMAIL":
                    email = value.strip().strip('"').strip("'")
    if "@" not in email:
        raise SystemExit(
            "SEC_EMAIL is not set. Add a line `SEC_EMAIL=you@example.com` to .env "
            "(local) or the SEC_EMAIL secret (GitHub Actions)."
        )
    return email


def user_agent() -> str:
    return f"Personal stock dashboard {_load_email()}"


def get_json(url: str, retries: int = 4) -> dict:
    """GET a JSON document from SEC with rate limiting and retry on 429/5xx."""
    global _last_request
    headers = {"User-Agent": user_agent(), "Accept-Encoding": "gzip"}
    for attempt in range(retries + 1):
        wait = MIN_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return json.loads(body)
        except urllib.error.HTTPError as err:
            if err.code in (403, 429, 500, 502, 503, 504) and attempt < retries:  # 403 can be the SEC's rate limit
                time.sleep(2 ** attempt)
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError("unreachable")


def cik10(cik: int | str) -> str:
    return str(int(cik)).zfill(10)


def filing_index_url(cik: int | str, accession: str) -> str:
    """Link to a filing's index page on EDGAR, e.g. 0000002488-24-000012."""
    return (
        f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
        f"{accession.replace('-', '')}/{accession}-index.htm"
    )
