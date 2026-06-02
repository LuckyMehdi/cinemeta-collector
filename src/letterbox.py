import json
from bs4 import BeautifulSoup
from curl_cffi import requests

def get_letterboxd_metrics(url: str):
    print(f"Fetching data from: {url}...")
    
    # Define a normal browser user-agent to complement the TLS impersonation
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        # The key parameter here is 'impersonate'. 
        # Valid options include "chrome110", "chrome120", "safari_17_0", "firefox120", etc.
        response = requests.get(url, headers=headers, impersonate="chrome120", timeout=15)
        
        if response.status_code != 200:
            print(f"Failed to fetch page. Status code: {response.status_code}")
            return None

        # Parse HTML output via BeautifulSoup
        soup = BeautifulSoup(response.text, "html.parser")
        
        # Find the JSON-LD script containing the movie metadata
        script_tag = soup.find("script", type="application/ld+json")
        
        if not script_tag:
            print("Could not find the structured metadata script tag on the page.")
            return None
            
        # Clean and parse the internal JSON block
        # Letterboxd sometimes wraps JSON inside CDATA comments, so we strip out common wrappers
        raw_json = script_tag.string.strip()
        if raw_json.startswith("/* <![CDATA[ */"):
            raw_json = raw_json.replace("/* <![CDATA[ */", "").replace("/* ]]> */", "").strip()

        movie_data = json.loads(raw_json)
        
        # Pull the specific nested metrics targets safely
        rating_group = movie_data.get("aggregateRating", {})
        rating_value = rating_group.get("ratingValue", "N/A")
        rating_count = rating_group.get("ratingCount", "N/A")
        movie_title = movie_data.get("name", "Unknown Title")
        
        return {
            "title": movie_title,
            "average_rating": rating_value,
            "num_votes": rating_count
        }

    except Exception as e:
        print(f"An error occurred while processing: {e}")
        return None


if __name__ == "__main__":
    # Test target URL: Bong Joon Ho's 'Mother' (2009)
    target_url = "https://letterboxd.com/imdb/tt1216496/"
    
    results = get_letterboxd_metrics(target_url)
    
    if results:
        print("\n── Extracted Metrics ────────────────")
        print(f"Title:          {results['title']}")
        print(f"Avg Rating:     {results['average_rating']} / 5")
        print(f"Total Votes:    {results['num_votes']:,}")
