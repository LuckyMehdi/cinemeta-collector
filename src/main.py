"""
IMDb Non-Commercial Dataset Fetcher  —  Polars edition
=======================================================
Uses Polars lazy scanning so files are NEVER fully loaded into RAM.
Only matching rows are read and collected.

Fields extracted:
  rating, numVotes, actors, directors, writers,
  genres, region, language, titleType

Usage examples:
  # Use already-downloaded files (default)
  python imdb_fetcher.py --ids tt0111161 tt0068646

  # Point to folder where you saved the .tsv.gz files
  python imdb_fetcher.py --ids tt0111161 --data-dir /path/to/imdb_files

  # Force re-download ALL files
  python imdb_fetcher.py --ids tt0111161 --update

  # Re-download specific files only
  python imdb_fetcher.py --ids tt0111161 --update basics ratings

  # Read IDs from a text file (one tconst per line)
  python imdb_fetcher.py --file my_films.txt --output results.csv

Requirements:
  pip install polars requests tqdm
"""

import argparse
import gzip
import shutil
from pathlib import Path

import polars as pl
import requests
from tqdm import tqdm

# ── Dataset definitions ───────────────────────────────────────────────────────

DATASETS = {
    "basics":     "https://datasets.imdbws.com/title.basics.tsv.gz",
    "ratings":    "https://datasets.imdbws.com/title.ratings.tsv.gz",
    "crew":       "https://datasets.imdbws.com/title.crew.tsv.gz",
    "principals": "https://datasets.imdbws.com/title.principals.tsv.gz",
    "names":      "https://datasets.imdbws.com/name.basics.tsv.gz",
    "akas":       "https://datasets.imdbws.com/title.akas.tsv.gz",
}

# ── Download helpers ──────────────────────────────────────────────────────────

def download_file(name: str, url: str, dest: Path) -> None:
    """Download a single dataset with a progress bar."""
    print(f"  [download] {name} → {dest}")
    r = requests.get(url, stream=True, timeout=60)
    r.raise_for_status()
    total = int(r.headers.get("content-length", 0))
    with open(dest, "wb") as f, tqdm(total=total, unit="B", unit_scale=True, desc=name) as bar:
        for chunk in r.iter_content(chunk_size=1 << 20):
            f.write(chunk)
            bar.update(len(chunk))


def ensure_files(data_dir: Path, update: list[str] | None = None) -> dict[str, Path]:
    """
    Return {name: path} for every dataset.
    - Missing files are downloaded automatically.
    - `update=["all"]`         → re-download everything
    - `update=["basics","ratings"]` → re-download only those files
    - `update=None`            → never download (use what's on disk)
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    update_all = update and "all" in update
    paths: dict[str, Path] = {}

    for name, url in DATASETS.items():
        dest = data_dir / f"{name}.tsv.gz"
        force = update_all or (update and name in update)

        if force and dest.exists():
            print(f"  [update]  removing old {name}.tsv.gz")
            dest.unlink()
            # Also remove decompressed sibling if present
            tsv = dest.with_suffix("")
            if tsv.exists():
                tsv.unlink()

        if not dest.exists():
            download_file(name, url, dest)
        else:
            print(f"  [cache]   {name}.tsv.gz found, skipping download.")

        paths[name] = dest

    return paths


# ── Polars lazy scan helper ───────────────────────────────────────────────────

def _read_header(path: Path) -> list[str]:
    """Read just the first line of a .tsv.gz to get column names."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.readline().rstrip("\n").split("\t")


def lazy_scan(path: Path, columns: list[str] | None = None) -> pl.LazyFrame:
    """
    Lazily scan a .tsv.gz file and select only the needed columns.

    - Column selection via .select() after scan (scan_csv has no columns param).
    - schema_overrides forces every column to Utf8 via the header names,
      avoiding any type-inference RAM spike and the infer_schema=False bug.
    - Decompresses to a sibling .tsv on first use if gz scan is unsupported.
    """
    # Build an all-Utf8 schema from the actual header so Polars infers nothing
    header = _read_header(path)
    all_utf8 = {col: pl.Utf8 for col in header}

    scan_kwargs = dict(
        separator="\t",
        null_values=r"\N",
        schema_overrides=all_utf8,
        truncate_ragged_lines=True,
        infer_schema_length=0,
        quote_char=None,   # TSV has no quoting — double quotes in titles must be treated as plain text
    )

    # Try native gz scan first
    try:
        lf = pl.scan_csv(path, **scan_kwargs)
        lf.limit(1).collect()   # smoke-test: raises if gz not supported
        if columns:
            lf = lf.select(columns)
        return lf
    except Exception:
        pass

    # Fallback: decompress once to a sibling .tsv file, then scan that
    tsv_path = path.with_suffix("")   # strips .gz → e.g. basics.tsv
    if not tsv_path.exists():
        print(f"  [decompress] {path.name} …")
        with gzip.open(path, "rb") as f_in, open(tsv_path, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)

    lf = pl.scan_csv(tsv_path, **scan_kwargs)
    if columns:
        lf = lf.select(columns)
    return lf


# ── Core fetch ────────────────────────────────────────────────────────────────

def fetch(tconst_list: list[str], paths: dict[str, Path], output_csv: str = "imdb_results.csv") -> pl.DataFrame:
    ids = list(set(tconst_list))
    print(f"\n🎬  Fetching {len(ids)} title(s) — Polars lazy scan (low RAM).\n")

    # 1. basics ────────────────────────────────────────────────────────────────
    print("[1/6] basics …")
    basics = (
        lazy_scan(paths["basics"], ["tconst", "titleType", "primaryTitle", "startYear", "genres"])
        .filter(pl.col("tconst").is_in(ids))
        .collect()
    )

    # 2. ratings ───────────────────────────────────────────────────────────────
    print("[2/6] ratings …")
    ratings = (
        lazy_scan(paths["ratings"], ["tconst", "averageRating", "numVotes"])
        .filter(pl.col("tconst").is_in(ids))
        .collect()
    )

    # 3. crew ──────────────────────────────────────────────────────────────────
    print("[3/6] crew …")
    crew = (
        lazy_scan(paths["crew"], ["tconst", "directors", "writers"])
        .filter(pl.col("tconst").is_in(ids))
        .collect()
    )

    # 4. principals → actors / actresses only ──────────────────────────────────
    print("[4/6] principals …")
    principals = (
        lazy_scan(paths["principals"], ["tconst", "nconst", "category"])
        .filter(
            pl.col("tconst").is_in(ids) &
            pl.col("category").is_in(["actor", "actress"])
        )
        .collect()
    )

    # 5. names → resolve all nconst IDs → real names ───────────────────────────
    print("[5/6] names …")
    actor_nconsts = principals["nconst"].drop_nulls().to_list()
    crew_nconsts: list[str] = []
    for col in ("directors", "writers"):
        for cell in crew[col].drop_nulls().to_list():
            crew_nconsts.extend(cell.split(","))

    all_nconsts = list(set(actor_nconsts + crew_nconsts))

    names_df = (
        lazy_scan(paths["names"], ["nconst", "primaryName"])
        .filter(pl.col("nconst").is_in(all_nconsts))
        .collect()
    )
    name_map: dict[str, str] = dict(
        zip(names_df["nconst"].to_list(), names_df["primaryName"].to_list())
    )

    # 6. akas → region + language ──────────────────────────────────────────────
    print("[6/6] akas …")
    akas = (
        lazy_scan(paths["akas"], ["titleId", "region", "language", "isOriginalTitle"])
        .filter(pl.col("titleId").is_in(ids))
        .collect()
    )
    orig  = akas.filter(pl.col("isOriginalTitle") == "1").unique("titleId", keep="first")
    other = akas.unique("titleId", keep="first")
    akas_clean = (
        pl.concat([orig, other])
        .unique("titleId", keep="first")
        .rename({"titleId": "tconst"})
        .select(["tconst", "region", "language"])
    )

    # ── Resolve nconst IDs → names ─────────────────────────────────────────────

    def resolve(cell: str | None) -> str:
        """Convert comma-separated nconst IDs to real names. Returns "" for null/empty."""
        if not cell:
            return ""
        return ", ".join(name_map.get(n, n) for n in cell.split(",") if n.strip())

    crew = crew.with_columns([
        pl.col("directors").map_elements(resolve, return_dtype=pl.Utf8).replace("", None),
        pl.col("writers").map_elements(resolve,   return_dtype=pl.Utf8).replace("", None),
    ])

    actors_agg = (
        principals
        .with_columns(pl.col("nconst").replace(name_map).alias("actorName"))
        .group_by("tconst")
        .agg(pl.col("actorName").drop_nulls().str.join(", ").alias("actors"))
    )

    # ── Final join ─────────────────────────────────────────────────────────────
    result = (
        basics
        .join(ratings,    on="tconst", how="left")
        .join(crew,       on="tconst", how="left")
        .join(actors_agg, on="tconst", how="left")
        .join(akas_clean, on="tconst", how="left")
        .rename({
            "tconst":        "imdb_id",
            "primaryTitle":  "title",
            "startYear":     "year",
            "averageRating": "rating",
        })
        .select([
            "imdb_id", "title", "titleType", "year", "genres",
            "rating", "numVotes",
            "directors", "writers", "actors",
            "region", "language",
        ])
    )

    # ── Null summary report ────────────────────────────────────────────────────
    null_counts = {col: result[col].null_count() for col in result.columns}
    missing = {col: cnt for col, cnt in null_counts.items() if cnt > 0}
    if missing:
        print("⚠️  Missing data in result:")
        for col, cnt in missing.items():
            pct = cnt / len(result) * 100
            print(f"     {col:<15} {cnt:>4} / {len(result)} rows missing  ({pct:.0f}%)")
    else:
        print("✅  No missing data.")

    # Titles that had NO match in basics (unknown tconst IDs)
    found_ids = set(result["imdb_id"].to_list())
    not_found = [i for i in ids if i not in found_ids]
    if not_found:
        print(f"\n⚠️  {len(not_found)} ID(s) not found in IMDb datasets:")
        for i in not_found:
            print(f"     {i}")

    result.write_csv(output_csv)
    print(f"\n✅  Done! Saved to: {output_csv}\n")
    print(result)
    return result


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Fetch IMDb data using Polars lazy scan (low RAM).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
examples:
  python imdb_fetcher.py --ids tt0111161 tt0068646
  python imdb_fetcher.py --file films.txt --data-dir ~/imdb_data
  python imdb_fetcher.py --ids tt0111161 --update            # re-download ALL
  python imdb_fetcher.py --ids tt0111161 --update basics ratings  # specific files

available dataset names for --update:
  {", ".join(DATASETS)}
        """,
    )

    # IDs
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids",  nargs="+", metavar="TCONST",
                       help="IMDb tconst IDs, e.g. tt0111161 tt0068646")
    group.add_argument("--file", metavar="PATH",
                       help="Text file with one tconst per line")

    # Data directory
    parser.add_argument("--data-dir", default="./imdb_data", metavar="DIR",
                        help="Folder with .tsv.gz files (default: ./imdb_data)")

    # Update flag
    parser.add_argument(
        "--update", nargs="*", metavar="NAME",
        help=(
            "Re-download files before running. "
            "No names = update ALL. "
            "Names = update only those files."
        ),
    )

    # Output
    parser.add_argument("--output", default="imdb_results.csv", metavar="FILE",
                        help="Output CSV (default: imdb_results.csv)")

    args = parser.parse_args()

    # --update          → args.update == []   → treat as "all"
    # --update basics   → args.update == ["basics"]
    # (omitted)         → args.update == None → skip downloads
    update: list[str] | None = None
    if args.update is not None:
        update = args.update if args.update else ["all"]

    tconsts = args.ids if args.ids else [l.strip() for l in open(args.file) if l.strip()]

    paths = ensure_files(Path(args.data_dir), update=update)
    fetch(tconsts, paths, args.output)


if __name__ == "__main__":
    main()
