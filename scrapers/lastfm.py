"""Last.fm scraper - fetches listening time for a given day."""

import os
import sys
import time
import requests
from datetime import date, datetime, timedelta
from .db import upsert_metric

# Average track length assumption (in seconds)
AVG_TRACK_LENGTH_SECONDS = 210  # 3.5 minutes


def get_scrobbles_for_date(api_key: str, username: str, target_date: date) -> list[dict]:
    """Fetch all scrobbles for a specific date."""
    start_of_day = datetime.combine(target_date, datetime.min.time())
    end_of_day = datetime.combine(target_date, datetime.max.time())

    from_ts = int(start_of_day.timestamp())
    to_ts = int(end_of_day.timestamp())

    all_tracks = []
    page = 1

    while True:
        response = requests.get(
            "https://ws.audioscrobbler.com/2.0/",
            params={
                "method": "user.getrecenttracks",
                "user": username,
                "api_key": api_key,
                "format": "json",
                "from": from_ts,
                "to": to_ts,
                "limit": 200,
                "page": page,
            },
        )
        response.raise_for_status()
        data = response.json()

        tracks = data.get("recenttracks", {}).get("track", [])
        if not tracks:
            break

        # API returns a dict instead of list when there's only one track
        if isinstance(tracks, dict):
            tracks = [tracks]

        # Filter out "now playing" tracks (they don't have a date)
        completed_tracks = [t for t in tracks if t.get("date")]
        all_tracks.extend(completed_tracks)

        # Check if there are more pages
        attr = data.get("recenttracks", {}).get("@attr", {})
        total_pages = int(attr.get("totalPages", 1))
        if page >= total_pages:
            break
        page += 1

    return all_tracks


def calculate_listening_hours(tracks: list[dict]) -> float:
    """Calculate estimated listening hours from track count."""
    # Last.fm doesn't provide track duration in recent tracks API
    # Use average track length estimate
    total_seconds = len(tracks) * AVG_TRACK_LENGTH_SECONDS
    return total_seconds / 3600.0


def scrape_date(target_date: date) -> float:
    """Scrape and store Last.fm data for a specific date."""
    api_key = os.environ["LASTFM_API_KEY"]
    username = os.environ["LASTFM_USERNAME"]

    tracks = get_scrobbles_for_date(api_key, username, target_date)
    hours = calculate_listening_hours(tracks)
    upsert_metric(target_date, lastfm_hours=hours)
    return hours


def backfill(days: int = 365) -> None:
    """Backfill historical data."""
    api_key = os.environ["LASTFM_API_KEY"]
    username = os.environ["LASTFM_USERNAME"]
    today = date.today()

    for i in range(days):
        target_date = today - timedelta(days=i + 1)

        # Retry logic for transient errors
        for attempt in range(3):
            try:
                tracks = get_scrobbles_for_date(api_key, username, target_date)
                break
            except requests.exceptions.HTTPError as e:
                if e.response.status_code >= 500:
                    print(f"Server error, retrying in 5s...", flush=True)
                    time.sleep(5)
                else:
                    raise
        else:
            print(f"{target_date}: SKIPPED (server error)", flush=True)
            continue

        hours = calculate_listening_hours(tracks)
        upsert_metric(target_date, lastfm_hours=hours)
        print(f"{target_date}: {hours:.2f} hours ({len(tracks)} tracks)", flush=True)

        # Rate limit: be nice to the API
        time.sleep(0.5)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
        backfill(days)
    else:
        # Default: scrape yesterday
        yesterday = date.today() - timedelta(days=1)
        hours = scrape_date(yesterday)
        print(f"Last.fm {yesterday}: {hours:.2f} hours")
