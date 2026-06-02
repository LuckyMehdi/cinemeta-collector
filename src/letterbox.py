import json
from html.parser import HTMLParser


LETTERBOXD_IMDB_URL = "https://letterboxd.com/imdb/{imdb_id}/"


def get_letterboxd_metrics_by_imdb_id(imdb_id: str) -> dict | None:
    return get_letterboxd_metrics(LETTERBOXD_IMDB_URL.format(imdb_id=imdb_id))


def get_letterboxd_metrics(url: str) -> dict | None:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        response = _get(url, headers)
        if response.status_code != 200:
            print(f"  [Letterboxd miss] HTTP {response.status_code}: {url}")
            return None

        raw_json = _extract_json_ld(response.text)
        if not raw_json:
            print(f"  [Letterboxd miss] no JSON-LD metadata: {url}")
            return None

        movie_data = json.loads(_clean_json_ld(raw_json))
        aggregate_rating = movie_data.get("aggregateRating") or {}

        return {
            "letterbox_rating": aggregate_rating.get("ratingValue", ""),
            "letterbox_votes": aggregate_rating.get("ratingCount", ""),
        }
    except Exception as exc:
        print(f"  [Letterboxd error] {url}: {exc}")
        return None


def _get(url: str, headers: dict):
    try:
        from curl_cffi import requests as curl_requests

        return curl_requests.get(url, headers=headers, impersonate="chrome120", timeout=15)
    except ModuleNotFoundError:
        import requests

        return requests.get(url, headers=headers, timeout=15)


def _extract_json_ld(html: str) -> str:
    parser = JsonLdParser()
    parser.feed(html)
    return parser.first_json_ld


def _clean_json_ld(raw_json: str) -> str:
    return (
        raw_json.strip()
        .replace("/* <![CDATA[ */", "")
        .replace("/* ]]> */", "")
        .strip()
    )


class JsonLdParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.first_json_ld = ""
        self._capturing = False
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "script" or self.first_json_ld:
            return
        attr_map = {key: value for key, value in attrs}
        if attr_map.get("type") == "application/ld+json":
            self._capturing = True
            self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._capturing:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._capturing:
            self.first_json_ld = "".join(self._chunks)
            self._capturing = False
