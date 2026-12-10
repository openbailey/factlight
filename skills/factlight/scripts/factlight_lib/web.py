"""Download the web pages a report cites, so that they can be checked like any other file."""

from __future__ import annotations

import gzip
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

from . import InputError
from .documents import READERS, decode

INDEX = "factlight-urls.json"  # in the download folder: {file name: address}, and under "failed" {address: reason}
MAX_URLS = 60
MAX_BYTES = 40_000_000
TIMEOUT = 20
REDIRECTS = 5
AGENT = "Mozilla/5.0 (compatible; factlight; +https://github.com/openbailey/factlight)"

_URL = re.compile(r"https?://[^\s<>\"'`\\^{}|]+", re.IGNORECASE)
_EXTERNAL = re.compile(r'Target="(https?://[^"]+)"[^>]*TargetMode="External"|TargetMode="External"[^>]*Target="(https?://[^"]+)"')
_TYPES = {"application/pdf": ".pdf", "text/html": ".html", "application/xhtml+xml": ".html", "text/plain": ".txt",
          "text/markdown": ".md", "text/csv": ".csv",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
          "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}


def urls_in(report: Path) -> list[str]:
    """Web addresses in a report, in order of first appearance."""
    if not report.is_file():
        raise InputError(f"report not found: {report}")
    data = report.read_bytes()
    if data[:2] == b"PK":  # Word, PowerPoint and HWPX keep link targets in separate parts of a zip file
        with zipfile.ZipFile(report) as archive:
            parts = [archive.read(n).decode("utf-8", "replace") for n in archive.namelist() if n.endswith((".rels", ".xml"))]
        found = [a or b for part in parts for a, b in _EXTERNAL.findall(part)]
        found += [u for part in parts for u in _URL.findall(re.sub(r"<[^>]+>", " ", part))]
    else:
        found = _URL.findall(decode(data))
    return list(dict.fromkeys(filter(None, map(_clean, found))))


def _clean(url: str) -> str:
    url = url.replace("&amp;", "&")
    while url and (url[-1] in ".,;:!?*~'\"" or any(url[-1] == close and url.count(opener) < url.count(close)
                                                   for opener, close in ("()", "[]"))):
        url = url[:-1]
    url = urldefrag(url).url
    return url if urlsplit(url).hostname else ""


class _Refused(Exception):
    pass


def _connect(url: str) -> http.client.HTTPConnection:
    """Connects to the address that was checked, so that a second DNS answer cannot point somewhere else."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise _Refused("not an http or https address")
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    try:
        found = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise _Refused(f"host not found ({error})") from error
    addresses = list(dict.fromkeys(info[4][0] for info in found))
    if not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise _Refused("address inside a private network")
    problem: Exception | None = None
    for address in addresses:
        try:
            sock = socket.create_connection((address, port), TIMEOUT)
            if secure:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
        except OSError as error:
            problem = error
            continue
        connection = (http.client.HTTPSConnection if secure else http.client.HTTPConnection)(parts.hostname, port, timeout=TIMEOUT)
        connection.sock = sock
        return connection
    raise _Refused(f"cannot connect ({problem})")


def _get(url: str) -> tuple[bytes, str, str]:
    """Body, content type and charset of a public page."""
    for _ in range(REDIRECTS + 1):
        connection = _connect(url)
        try:
            parts = urlsplit(url)
            connection.request("GET", (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), headers={
                "User-Agent": AGENT, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.5", "Accept-Encoding": "gzip"})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                url = urljoin(url, response.getheader("Location"))
                continue
            if response.status != 200:
                raise _Refused(f"the site answered {response.status} {response.reason}")
            body = response.read(MAX_BYTES + 1)
            encoding = (response.getheader("Content-Encoding") or "").lower()
            if encoding in ("gzip", "x-gzip"):
                body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(MAX_BYTES + 1)
            elif encoding == "deflate":
                body = zlib.decompressobj().decompress(body, MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise _Refused(f"larger than {MAX_BYTES // 1_000_000} MB")
            kind, _, rest = (response.getheader("Content-Type") or "").partition(";")
            charset = re.search(r"charset=\"?([\w-]+)", rest, re.IGNORECASE)
            return body, kind.strip().lower(), charset[1] if charset else ""
        except (OSError, http.client.HTTPException, EOFError, zlib.error) as error:
            raise _Refused(f"download failed ({type(error).__name__}: {error})") from error
        finally:
            connection.close()
    raise _Refused("too many redirects")


def _suffix(url: str, kind: str, body: bytes) -> str:
    if body[:5] == b"%PDF-":
        return ".pdf"
    named = Path(urlsplit(url).path).suffix.lower()
    if kind in ("application/octet-stream", "binary/octet-stream", "") and named in READERS:
        return named
    if kind not in _TYPES:
        raise _Refused(f"{kind or 'unknown type'} cannot be read")
    return named if named in READERS and READERS[named] is READERS[_TYPES[kind]] else _TYPES[kind]


def _name(url: str, suffix: str, taken: set[str]) -> str:
    parts = urlsplit(url)
    stem = re.sub(r"[^\w.-]+", "-", (parts.hostname or "").removeprefix("www.") + parts.path + ("-" + parts.query if parts.query else ""))
    stem = re.sub(r"-{2,}", "-", re.sub(r"\.{2,}", "-", stem)).strip("-.")[:80].removesuffix(suffix).strip("-.") or "page"
    name, n = stem + suffix, 1
    while name.lower() in taken:
        n += 1
        name = f"{stem}-{n}{suffix}"
    taken.add(name.lower())
    return name


def fetch(urls: list[str], folder: Path) -> dict:
    """Saves each address as a file in the folder. A page that cannot be downloaded is reported, never guessed."""
    folder.mkdir(parents=True, exist_ok=True)
    index_path = folder / INDEX
    index, earlier = _index(folder)
    have = {url: name for name, url in index.items() if (folder / name).is_file()}
    urls = list(dict.fromkeys(filter(None, map(_clean, urls))))
    wanted, skipped = [u for u in urls if u not in have][:MAX_URLS], [u for u in urls if u not in have][MAX_URLS:]

    def one(url: str) -> tuple[str, bytes, str] | str:
        try:
            body, kind, charset = _get(url)
            suffix = _suffix(url, kind, body)
        except _Refused as refusal:
            return str(refusal)
        if suffix == ".html" and charset and not re.search(rb"<meta[^>]+charset=", body[:4096], re.IGNORECASE):
            body = f'<meta charset="{charset}">'.encode() + body
        return url, body, suffix

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(one, wanted))
    taken = {p.name.lower() for p in folder.iterdir()}
    saved, failed = [], [{"url": u, "why": f"more than {MAX_URLS} addresses; run fetch again for the rest"} for u in skipped]
    for url, result in zip(wanted, results):
        if isinstance(result, str):
            failed.append({"url": url, "why": result})
            continue
        name = _name(url, result[2], taken)
        (folder / name).write_bytes(result[1])
        index[name] = url
        saved.append({"url": url, "source": name})
    refused = {**earlier, **{f["url"]: f["why"] for f in failed}}
    refused = {url: why for url, why in refused.items() if url not in index.values()}
    index_path.write_text(json.dumps({**index, **({"failed": refused} if refused else {})}, ensure_ascii=False, indent=2), "utf-8")
    return {"folder": str(folder), "saved": saved + [{"url": u, "source": have[u]} for u in urls if u in have], "failed": failed}


def _index(location: Path) -> tuple[dict[str, str], dict[str, str]]:
    path = location / INDEX if location.is_dir() else location.parent / INDEX
    try:
        data = json.loads(path.read_text("utf-8"))
        failed = data.pop("failed", {})
        return ({str(k): v for k, v in data.items() if isinstance(v, str) and v.startswith(("http://", "https://"))},
                {str(k): str(v) for k, v in failed.items()})
    except (OSError, ValueError, AttributeError):
        return {}, {}


def links(location: Path) -> dict[str, str]:
    """Source name -> the address it was downloaded from."""
    return _index(location)[0]


def not_fetched(location: Path) -> list[dict]:
    """Addresses that could not be downloaded, in the form of unread sources."""
    return [{"source": url, "why": f"not downloaded: {why}"} for url, why in _index(location)[1].items()]
