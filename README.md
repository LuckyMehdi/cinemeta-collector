# Film Data Collector

Collect film data by IMDb ID from three sources and write one CSV:

1. TMDB for title metadata, genres, cast, writers, and directors.
2. OMDB for country, runtime, awards, IMDb rating/votes, Metascore, Rotten Tomatoes, and Metacritic.
3. Letterboxd for rating and vote count.

The workflow is data-oriented: each collector enriches plain row dictionaries, and `src/main.py` writes the final CSV. Source-specific logic stays separated in `src/tmdb_fetcher.py`, `src/omdb_fetcher.py`, and `src/letterbox.py`.

## Requirements

- Python 3.10+
- TMDB API read access token
- OMDB API key

## Setup

Linux:

```bash
bash scripts/setup_linux.sh
source .venv/bin/activate
```

macOS:

```bash
bash scripts/setup_mac.sh
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.\scripts\setup_windows.ps1
.\.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

```bat
scripts\setup_windows.bat
.venv\Scripts\activate.bat
```

Create `src/.env`:

```env
TMDB_TOKEN=your_tmdb_read_access_token
OMDB_API_KEY=your_omdb_api_key
```

## Usage

Collect one IMDb ID:

```bash
python src/main.py --ids tt1216496 --output src/results.csv
```

Collect many IMDb IDs:

```bash
python src/main.py --ids tt1216496 tt0111161 tt0068646 --output src/results.csv
```

Read IDs from a text file, one IMDb ID per line:

```bash
python src/main.py --file ids.txt --output src/results.csv
```

Letterboxd is requested after TMDB and OMDB. For multiple IDs, the workflow waits a random 10 to 15 seconds between Letterboxd requests.

## Output

The CSV includes:

```text
imdb_id, tmdb_id, media_type, title, release_date, genres, actors, writers,
directors, country, runtime, awards, imdbRating, imdbVotes, metascore,
rotten_tomatoes, metacritic_rating, letterbox_rating, letterbox_votes
```

## License

MIT. See `LICENSE`.
