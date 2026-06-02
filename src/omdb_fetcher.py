import time

import requests


class OMDBClient:
    BASE_URL = "https://www.omdbapi.com/"

    def __init__(self, api_key: str, retry_wait: float = 2.0):
        self.api_key = api_key
        self.retry_wait = retry_wait
        self.session = requests.Session()

    def get_by_imdb_id(self, imdb_id: str) -> dict | None:
        params = {"i": imdb_id, "apikey": self.api_key}
        for attempt in range(3):
            try:
                response = self.session.get(self.BASE_URL, params=params, timeout=15)
                if response.status_code == 429:
                    print(f"  [OMDB rate limit] waiting {self.retry_wait:.1f}s")
                    time.sleep(self.retry_wait)
                    continue
                response.raise_for_status()
                data = response.json()
                if data.get("Response") == "False":
                    print(f"  [OMDB miss] {imdb_id}: {data.get('Error', 'unknown error')}")
                    return None
                return data
            except requests.RequestException as exc:
                print(f"  [OMDB error] {imdb_id}: {exc.__class__.__name__}")
                if attempt < 2:
                    time.sleep(self.retry_wait)
        return None


def collect_omdb_data(rows: list[dict], api_key: str) -> list[dict]:
    client = OMDBClient(api_key)
    print(f"[2/3] OMDB: enriching {len(rows)} row(s)")

    for row in rows:
        row.update(_empty_omdb_fields())
        imdb_id = row["imdb_id"]
        data = client.get_by_imdb_id(imdb_id)
        if not data:
            continue

        row["country"] = data.get("Country", "")
        row["awards"] = data.get("Awards", "")
        row["imdbRating"] = data.get("imdbRating", "")
        row["imdbVotes"] = data.get("imdbVotes", "")
        row["metascore"] = data.get("Metascore", "")
        row["runtime"] = data.get("Runtime", "")

        for rating in data.get("Ratings", []):
            source = rating.get("Source")
            if source == "Rotten Tomatoes":
                row["rotten_tomatoes"] = rating.get("Value", "")
            elif source == "Metacritic":
                row["metacritic_rating"] = rating.get("Value", "")

        print(f"  [OMDB ok] {imdb_id}: IMDb {row['imdbRating'] or 'N/A'}")

    return rows


def _empty_omdb_fields() -> dict:
    return {
        "country": "",
        "awards": "",
        "imdbRating": "",
        "imdbVotes": "",
        "metascore": "",
        "rotten_tomatoes": "",
        "metacritic_rating": "",
        "runtime": "",
    }
