import argparse
import csv
import os
import random
import time
from pathlib import Path

from letterbox import get_letterboxd_metrics_by_imdb_id
from omdb_fetcher import collect_omdb_data
from tmdb_fetcher import collect_tmdb_data


OUTPUT_COLUMNS = [
    "imdb_id",
    "tmdb_id",
    "media_type",
    "title",
    "release_date",
    "genres",
    "actors",
    "writers",
    "directors",
    "country",
    "runtime",
    "awards",
    "imdbRating",
    "imdbVotes",
    "metascore",
    "rotten_tomatoes",
    "metacritic_rating",
    "letterbox_rating",
    "letterbox_votes",
]


def run_workflow(imdb_ids: list[str], output_path: str, tmdb_token: str, omdb_api_key: str) -> list[dict]:
    ids = normalize_imdb_ids(imdb_ids)
    if not ids:
        raise ValueError("No IMDb IDs were provided.")

    rows = collect_tmdb_data(ids, tmdb_token)
    rows = collect_omdb_data(rows, omdb_api_key)
    rows = collect_letterboxd_data(rows)
    write_csv(rows, output_path)
    return rows


def collect_letterboxd_data(rows: list[dict], min_delay: float = 10.0, max_delay: float = 15.0) -> list[dict]:
    print(f"[3/3] Letterboxd: enriching {len(rows)} row(s)")

    for index, row in enumerate(rows):
        if index > 0:
            wait = random.uniform(min_delay, max_delay)
            print(f"  [Letterboxd wait] {wait:.1f}s before next request")
            time.sleep(wait)

        imdb_id = row["imdb_id"]
        row.update(_empty_letterboxd_fields())
        metrics = get_letterboxd_metrics_by_imdb_id(imdb_id)
        if metrics:
            row.update(metrics)
            print(f"  [Letterboxd ok] {imdb_id}: {row['letterbox_rating'] or 'N/A'}")

    return rows


def write_csv(rows: list[dict], output_path: str) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(_csv_row(row))

    print(f"Done. Saved CSV to {output}")


def normalize_imdb_ids(values: list[str]) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for value in values:
        imdb_id = value.strip()
        if not imdb_id or imdb_id in seen:
            continue
        seen.add(imdb_id)
        ids.append(imdb_id)
    return ids


def load_env_file(path: Path) -> None:
    if not path.exists():
        return

    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def read_ids_file(path: str) -> list[str]:
    return Path(path).read_text(encoding="utf-8").splitlines()


def _csv_row(row: dict) -> dict:
    csv_ready = {column: row.get(column, "") for column in OUTPUT_COLUMNS}
    for column in ("genres", "actors", "writers", "directors"):
        value = csv_ready[column]
        if isinstance(value, list):
            csv_ready[column] = " | ".join(value)
    return csv_ready


def _empty_letterboxd_fields() -> dict:
    return {
        "letterbox_rating": "",
        "letterbox_votes": "",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect film data from TMDB, OMDB, and Letterboxd into one CSV."
    )
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--ids", nargs="+", help="One or many IMDb IDs, e.g. tt1216496 tt0111161")
    input_group.add_argument("--file", help="Text file with one IMDb ID per line")
    parser.add_argument("--output", default="src/results.csv", help="Output CSV path")
    return parser.parse_args()


def main() -> None:
    load_env_file(Path(__file__).parent / ".env")
    load_env_file(Path.cwd() / ".env")

    args = parse_args()
    imdb_ids = args.ids if args.ids else read_ids_file(args.file)
    tmdb_token = os.environ.get("TMDB_TOKEN", "")
    omdb_api_key = os.environ.get("OMDB_API_KEY", "")

    missing = []
    if not tmdb_token:
        missing.append("TMDB_TOKEN")
    if not omdb_api_key:
        missing.append("OMDB_API_KEY")
    if missing:
        raise SystemExit(f"Missing required env variable(s): {', '.join(missing)}")

    run_workflow(imdb_ids, args.output, tmdb_token, omdb_api_key)


if __name__ == "__main__":
    main()
