import time

import requests


class TMDBClient:
    BASE_URL = "https://api.themoviedb.org/3"

    def __init__(self, token: str, retry_wait: float = 2.0):
        self.retry_wait = retry_wait
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        })

    def get(self, path: str, params: dict | None = None) -> dict | None:
        url = f"{self.BASE_URL}{path}"
        for attempt in range(3):
            try:
                response = self.session.get(url, params=params, timeout=15)
                if response.status_code == 404:
                    return None
                if response.status_code == 429:
                    wait = float(response.headers.get("Retry-After", self.retry_wait))
                    print(f"  [TMDB rate limit] waiting {wait:.1f}s")
                    time.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                print(f"  [TMDB error] {path}: {exc}")
                if attempt < 2:
                    time.sleep(self.retry_wait)
        return None


def collect_tmdb_data(imdb_ids: list[str], token: str) -> list[dict]:
    client = TMDBClient(token)
    movie_genres, tv_genres = _build_genre_maps(client)

    rows: list[dict] = []
    print(f"[1/3] TMDB: collecting {len(imdb_ids)} title(s)")

    for imdb_id in imdb_ids:
        row = _find_by_imdb_id(client, imdb_id)
        if not row:
            print(f"  [TMDB miss] {imdb_id}")
            rows.append(_empty_tmdb_row(imdb_id))
            continue

        genre_map = movie_genres if row["media_type"] == "movie" else tv_genres
        row["genres"] = [genre_map.get(gid, str(gid)) for gid in row.pop("genre_ids", [])]
        row.update(_fetch_credits(client, row["tmdb_id"], row["media_type"]))
        rows.append(row)
        print(f"  [TMDB ok] {imdb_id}: {row['title']}")

    return rows


def _build_genre_maps(client: TMDBClient) -> tuple[dict[int, str], dict[int, str]]:
    movie_data = client.get("/genre/movie/list") or {}
    tv_data = client.get("/genre/tv/list") or {}
    movie_genres = {item["id"]: item["name"] for item in movie_data.get("genres", [])}
    tv_genres = {item["id"]: item["name"] for item in tv_data.get("genres", [])}
    return movie_genres, tv_genres


def _find_by_imdb_id(client: TMDBClient, imdb_id: str) -> dict | None:
    data = client.get(f"/find/{imdb_id}", params={"external_source": "imdb_id"})
    if not data:
        return None

    result_groups = (("movie", "movie_results"), ("tv", "tv_results"))
    for media_type, key in result_groups:
        results = data.get(key, [])
        if not results:
            continue

        item = results[0]
        return {
            "imdb_id": imdb_id,
            "tmdb_id": item.get("id"),
            "media_type": media_type,
            "title": item.get("title") or item.get("name") or "",
            "release_date": item.get("release_date") or item.get("first_air_date") or "",
            "genres": [],
            "genre_ids": item.get("genre_ids", []),
            "actors": [],
            "writers": [],
            "directors": [],
        }

    return None


def _fetch_credits(client: TMDBClient, tmdb_id: int | None, media_type: str) -> dict:
    if not tmdb_id:
        return {"actors": [], "writers": [], "directors": []}

    data = client.get(f"/{media_type}/{tmdb_id}/credits")
    if not data:
        return {"actors": [], "writers": [], "directors": []}

    cast = data.get("cast", [])
    crew = data.get("crew", [])
    actors = [person.get("name", "") for person in cast if person.get("known_for_department") == "Acting"]
    writers = [person.get("name", "") for person in crew if person.get("known_for_department") == "Writing"]
    directors = [
        person.get("name", "")
        for person in crew
        if person.get("known_for_department") == "Directing" and person.get("job") == "Director"
    ]

    return {
        "actors": _dedupe_names(actors),
        "writers": _dedupe_names(writers),
        "directors": _dedupe_names(directors),
    }


def _dedupe_names(names: list[str]) -> list[str]:
    seen: set[str] = set()
    clean_names: list[str] = []
    for name in names:
        if not name or name in seen:
            continue
        seen.add(name)
        clean_names.append(name)
    return clean_names


def _empty_tmdb_row(imdb_id: str) -> dict:
    return {
        "imdb_id": imdb_id,
        "tmdb_id": "",
        "media_type": "",
        "title": "",
        "release_date": "",
        "genres": [],
        "actors": [],
        "writers": [],
        "directors": [],
    }
