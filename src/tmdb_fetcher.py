import argparse
import csv
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# Load .env from script directory first, then fall back to cwd
load_dotenv(Path(__file__).parent / ".env")
load_dotenv()   # fallback: cwd

# ── HTTP clients ──────────────────────────────────────────────────────────────

class TMDBClient:
    BASE = "https://api.themoviedb.org/3"

    def __init__(self, token: str, retry_wait: float = 2.0):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        })
        self.retry_wait = retry_wait

    def get(self, path: str, params: dict | None = None) -> dict | None:
        """GET request with basic rate-limit retry (429) and error handling."""
        url = f"{self.BASE}{path}"
        for attempt in range(3):
            try:
                r = self.session.get(url, params=params, timeout=10)
                if r.status_code == 429:
                    wait = float(r.headers.get("Retry-After", self.retry_wait))
                    print(f"  [TMDB rate limit] waiting {wait}s …")
                    time.sleep(wait)
                    continue
                if r.status_code == 404:
                    return None     # not found — caller handles it
                r.raise_for_status()
                return r.json()
            except requests.RequestException as e:
                print(f"  [TMDB error] {path}: {e}")
                if attempt < 2:
                    time.sleep(self.retry_wait)
        return None


class OMDBClient:
    BASE = "https://www.omdbapi.com/"

    def __init__(self, api_key: str, retry_wait: float = 2.0):
        self.session = requests.Session()
        self.api_key = api_key
        self.retry_wait = retry_wait

    def get_by_imdb_id(self, imdb_id: str) -> dict | None:
        """Fetch supplementary metrics and ratings from OMDB by IMDb ID."""
        params = {"i": imdb_id, "apikey": self.api_key}
        for attempt in range(3):
            try:
                r = self.session.get(self.BASE, params=params, timeout=10)
                if r.status_code == 429:
                    print(f"  [OMDB rate limit] waiting {self.retry_wait}s …")
                    time.sleep(self.retry_wait)
                    continue
                r.raise_for_status()
                data = r.json()
                if data.get("Response") == "False":
                    print(f"  [OMDB notice] {imdb_id}: {data.get('Error', 'Unknown error')}")
                    return None
                return data
            except requests.RequestException as e:
                print(f"  [OMDB error] {imdb_id}: {e}")
                if attempt < 2:
                    time.sleep(self.retry_wait)
        return None


# ── Genre maps ────────────────────────────────────────────────────────────────

def build_genre_maps(client: TMDBClient) -> tuple[dict[int, str], dict[int, str]]:
    """Fetch genre lists for movies and TV shows."""
    print("[1/5] Fetching TMDB genre maps …")

    movie_genres: dict[int, str] = {}
    tv_genres:    dict[int, str] = {}

    data = client.get("/genre/movie/list")
    if data:
        movie_genres = {g["id"]: g["name"] for g in data.get("genres", [])}

    data = client.get("/genre/tv/list")
    if data:
        tv_genres = {g["id"]: g["name"] for g in data.get("genres", [])}

    print(f"    movie genres: {len(movie_genres)}  |  tv genres: {len(tv_genres)}")
    return movie_genres, tv_genres


# ── Find by IMDb ID ───────────────────────────────────────────────────────────

def find_by_imdb_id(client: TMDBClient, imdb_id: str) -> dict | None:
    """Use /find/{imdb_id} to extract baseline TMDB target metadata."""
    data = client.get(f"/find/{imdb_id}", params={"external_source": "imdb_id"})
    if not data:
        return None

    for media_type, results_key in [("movie", "movie_results"), ("tv", "tv_results")]:
        results = data.get(results_key, [])
        if results:
            item = results[0]
            return {
                "imdb_id":      imdb_id,
                "tmdb_id":      item.get("id"),
                "media_type":   media_type,
                "title":        item.get("title") or item.get("name"),
                "genre_ids":    item.get("genre_ids", []),
                "release_date": item.get("release_date") or item.get("first_air_date"),
            }
    return None


# ── Credits ───────────────────────────────────────────────────────────────────

def _is_actor(person: dict) -> bool:
    return person.get("known_for_department") == "Acting"

def _is_writer(person: dict) -> bool:
    return person.get("known_for_department") == "Writing"

def _is_director(person: dict) -> bool:
    return (
        person.get("known_for_department") == "Directing"
        and person.get("job") == "Director"
    )


def fetch_credits(client: TMDBClient, tmdb_id: int, media_type: str) -> dict:
    """Fetch credits for a movie or tv show."""
    endpoint = f"/{media_type}/{tmdb_id}/credits"
    data = client.get(endpoint)
    if not data:
        return {"actors": [], "writers": [], "directors": []}

    cast = data.get("cast", [])
    crew = data.get("crew", [])

    actors    = [p["name"] for p in cast if _is_actor(p)]
    writers   = [p["name"] for p in crew if _is_writer(p)]
    directors = [p["name"] for p in crew if _is_director(p)]

    def dedup(lst: list[str]) -> list[str]:
        seen = set()
        return [x for x in lst if not (x in seen or seen.add(x))]

    return {
        "actors":    dedup(actors),
        "writers":   dedup(writers),
        "directors": dedup(directors),
    }


# ── Main fetch logic ──────────────────────────────────────────────────────────

def fetch_all(
    imdb_ids: list[str],
    tmdb_token: str,
    omdb_key: str,
    output_path: str = "tmdb_results.csv",
) -> list[dict]:

    tmdb_client = TMDBClient(tmdb_token)
    omdb_client = OMDBClient(omdb_key)

    # Step 1: TMDB genre maps
    movie_genre_map, tv_genre_map = build_genre_maps(tmdb_client)

    # Step 2: find each title by IMDb ID
    print(f"\n[2/5] Finding {len(imdb_ids)} title(s) via TMDB …")
    found: list[dict] = []
    not_found: list[str] = []

    for imdb_id in imdb_ids:
        result = find_by_imdb_id(tmdb_client, imdb_id)
        if result:
            found.append(result)
            print(f"  ✅  {imdb_id} → {result['media_type']} | {result['title']}")
        else:
            not_found.append(imdb_id)
            print(f"  ⚠️  {imdb_id} → not found on TMDB")

    if not_found:
        print(f"\n⚠️  {len(not_found)} ID(s) skipped on TMDB: {', '.join(not_found)}")

    # Step 3: resolve genre IDs → names
    print("\n[3/5] Resolving genre names …")
    for item in found:
        genre_map = movie_genre_map if item["media_type"] == "movie" else tv_genre_map
        item["genres"] = [genre_map.get(gid, str(gid)) for gid in item["genre_ids"]]

    # Step 4: fetch TMDB credits
    print("\n[4/5] Fetching TMDB credits …")
    for item in found:
        credits = fetch_credits(tmdb_client, item["tmdb_id"], item["media_type"])
        item.update(credits)
        print(f"  {item['imdb_id']} | actors: {len(item['actors'])} | "
              f"writers: {len(item['writers'])} | directors: {len(item['directors'])}")

    # Step 5: Supplement metadata & ratings via OMDB
    print("\n[5/5] Enriched metrics harvesting via OMDB …")
    for item in found:
        omdb_data = omdb_client.get_by_imdb_id(item["imdb_id"])
        
        # Define defaults for missing items
        item["country"] = ""
        item["awards"] = ""
        item["imdbRating"] = ""
        item["imdbVotes"] = ""
        item["metascore"] = ""
        item["rotten_tomatoes"] = ""
        item["metacritic_rating"] = ""

        if omdb_data:
            item["country"] = omdb_data.get("Country", "")
            item["awards"] = omdb_data.get("Awards", "")
            item["imdbRating"] = omdb_data.get("imdbRating", "")
            item["imdbVotes"] = omdb_data.get("imdbVotes", "")
            item["metascore"] = omdb_data.get("Metascore", "")
            
            # Safe parsing nested key ratings list
            ratings = omdb_data.get("Ratings", [])
            for r in ratings:
                source = r.get("Source")
                val = r.get("Value")
                if source == "Rotten Tomatoes":
                    item["rotten_tomatoes"] = val
                elif source == "Metacritic":
                    item["metacritic_rating"] = val
            
            print(f"  ✅  {item['imdb_id']} | RT: {item['rotten_tomatoes'] or 'N/A'} | IMDB: {item['imdbRating']}")
        else:
            print(f"  ⚠️  {item['imdb_id']} | Failed to pull OMDB context values")

    # Define all output structural targets
    columns = [
        "imdb_id", "tmdb_id", "media_type", "title", "release_date",
        "genres", "actors", "writers", "directors", "country", "awards", 
        "imdbRating", "imdbVotes", "metascore", "rotten_tomatoes", "metacritic_rating"
    ]
    
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for item in found:
            row = dict(item)
            for col in ("genres", "actors", "writers", "directors"):
                val = row.get(col)
                row[col] = " | ".join(val) if isinstance(val, list) else (val or "")
            writer.writerow(row)
            
    print(f"\n✅ Done! {len(found)} records saved to: {output_path}")

    # Null / empty field report
    print("\n── Missing data report ──────────────────────────────")
    fields = ["title", "release_date", "genres", "actors", "imdbRating", "rotten_tomatoes"]
    for item in found:
        missing = [f for f in fields if not item.get(f)]
        if missing:
            print(f"  ⚠️  {item['imdb_id']} ({item.get('title', '?')}) missing attributes: {', '.join(missing)}")

    return found


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Fetch movie/TV data from TMDB and OMDB by IMDb ID.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    env_tmdb = os.environ.get("TMDB_TOKEN")
    env_omdb = os.environ.get("OMDB_API_KEY")

    parser.add_argument(
        "--tmdb-token", default=env_tmdb, required=not env_tmdb,
        help="TMDB API Read Access Token (Bearer). Or set TMDB_TOKEN env.",
    )
    parser.add_argument(
        "--omdb-key", default=env_omdb, required=not env_omdb,
        help="OMDB API Key. Or set OMDB_API_KEY env variable.",
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids", nargs="+", metavar="IMDB_ID", help="IMDb IDs, e.g. tt0111161")
    group.add_argument("--file", metavar="PATH", help="Text file with one IMDb ID per line")

    parser.add_argument("--output", default="tmdb_results.csv", metavar="FILE", help="Output CSV file path")

    args = parser.parse_args()

    tmdb_token = args.tmdb_token or os.environ.get("TMDB_TOKEN")
    omdb_key = args.omdb_key or os.environ.get("OMDB_API_KEY")

    if not tmdb_token or not omdb_key:
        parser.error("Both TMDB authorization and OMDB keys must be provided via flags or environment variables.")

    ids = args.ids if args.ids else [l.strip() for l in open(args.file) if l.strip()]
    fetch_all(ids, tmdb_token, omdb_key, args.output)


if __name__ == "__main__":
    main()
