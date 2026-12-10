"""Source register: archive fixed files, record SHA-256, and pin study 24 inputs from its git tag."""
from __future__ import annotations

import datetime as dt
import hashlib
import subprocess
from pathlib import Path

import pandas as pd
import requests

USER_AGENT = "Mozilla/5.0"
TIMEOUT = 300  # the Commission's public MRL bulk export is about 370 MB
COLUMNS = ["source_id", "title", "url", "file", "sha256", "accessed", "status"]


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _kind(data: bytes) -> str:
    head = data[:2048].lstrip().lower()
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK"):
        return "zip"  # xlsx/docx are zip containers
    if head.startswith(b"{"):
        newline = data.find(b"\n")
        if newline > 0 and data[newline + 1 :].lstrip()[:1] == b"{":
            return "jsonl"
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        return "html"
    if b"\n" in data[:2048] and b"\x00" not in data[:2048]:
        return "csv"
    return "other"


def register(seed_csv: str, raw_dir: str, repo_root: str | Path = ".") -> pd.DataFrame:
    """Archive every seed row. fetch_method: script (GET), local (copy from local_path), author (browser download,
    expected at raw_dir/<source_id>.<ext>). Rows that cannot be archived get status author_download."""
    root = Path(repo_root)
    raw = root / raw_dir
    raw.mkdir(parents=True, exist_ok=True)
    seed = pd.read_csv(root / seed_csv, dtype=str).fillna("")
    today = dt.date.today().isoformat()
    rows = []
    for s in seed.itertuples():
        dest = raw / f"{s.source_id}.{s.ext}"
        status, accessed = "author_download", ""
        try:
            if dest.exists():
                data = dest.read_bytes()
            elif s.fetch_method == "local":
                data = Path(s.local_path).read_bytes()
            elif s.fetch_method == "script":
                r = requests.get(s.url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
                r.raise_for_status()
                data = r.content
            else:
                data = dest.read_bytes() if dest.exists() else b""
            want = "zip" if s.ext in ("xlsx", "docx") else s.ext
            if data and _kind(data) == want:
                dest.write_bytes(data)
                status, accessed = "archived", today
        except (requests.RequestException, OSError):
            pass
        rows.append({"source_id": s.source_id, "title": s.title, "url": s.url,
                     "file": dest.relative_to(root).as_posix() if status == "archived" else "",
                     "sha256": sha256(dest) if status == "archived" else "", "accessed": accessed,
                     "status": status})
    return pd.DataFrame(rows, columns=COLUMNS)


def pin_study24(study24_repo, tag: str, paths: list[str], codex_dir: str, dest) -> pd.DataFrame:
    """Copy committed files from study 24 at a git tag (not the working tree). Cached Codex pages were never
    committed (data_raw is git-ignored), so they are copied from the working tree and accepted only if their
    SHA-256 equals the hash recorded in the tagged data/codex_pages.csv."""
    import io
    src, out = Path(study24_repo), Path(dest)

    def show(p):
        return subprocess.run(["git", "-C", str(src), "show", f"{tag}:{p}"], capture_output=True, check=True).stdout

    rows = []
    for p in paths:
        f = out / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(show(p))
        rows.append({"path": p, "source_path": p, "tag": tag, "sha256": sha256(f)})
    pages = pd.read_csv(io.BytesIO(show("data/codex_pages.csv")), dtype=str)
    for name, expected in zip(pages.file, pages.sha256):
        data = (src / codex_dir / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"codex page {name} differs from the hash recorded at {tag}")
        f = out / "codex_pages" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        rows.append({"path": f"codex_pages/{name}", "source_path": f"{codex_dir}/{name}", "tag": tag,
                     "sha256": expected})
    return pd.DataFrame(rows)
