"""Strava scraper - fetches running distance for a given day."""

import os
import sys
import time
import requests
from datetime import date, datetime, timedelta
from .db import upsert_metric


def refresh_access_token() -> str:
    """Refresh the Strava access token using the refresh token."""
    client_id = os.environ["STRAVA_CLIENT_ID"]
    client_secret = os.environ["STRAVA_CLIENT_SECRET"]
    refresh_token = os.environ["STRAVA_REFRESH_TOKEN"]

    response = requests.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    response.raise_for_status()
    return response.json()["access_token"]


def get_activities_for_date(access_token: str, target_date: date) -> list[dict]:
    """Fetch all activities for a specific date."""
    # Convert date to epoch timestamps
    start_of_day = datetime.combine(target_date, datetime.min.time())
    end_of_day = datetime.combine(target_date, datetime.max.time())

    after = int(start_of_day.timestamp())
    before = int(end_of_day.timestamp())

    response = requests.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"after": after, "before": before, "per_page": 100},
    )
    response.raise_for_status()
    return response.json()


def sum_running_km(activities: list[dict]) -> float:
    """Sum distance (in km) for all Run activities."""
    total_meters = 0.0
    for activity in activities:
        if activity.get("type") == "Run":
            total_meters += activity.get("distance", 0)
    return total_meters / 1000.0


def scrape_date(target_date: date) -> float:
    """Scrape and store Strava data for a specific date."""
    access_token = refresh_access_token()
    activities = get_activities_for_date(access_token, target_date)
    km = sum_running_km(activities)
    upsert_metric(target_date, strava_km=km)
    return km


def backfill(days: int = 365) -> None:
    """Backfill historical data with rate limiting."""
    access_token = refresh_access_token()
    today = date.today()

    for i in range(days):
        target_date = today - timedelta(days=i + 1)

        # Retry logic for rate limits
        for attempt in range(3):
            try:
                activities = get_activities_for_date(access_token, target_date)
                break
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 429:
                    wait_time = 120 * (attempt + 1)
                    print(f"Rate limited, waiting {wait_time}s...", flush=True)
                    time.sleep(wait_time)
                else:
                    raise
        else:
            print(f"{target_date}: SKIPPED (rate limit)", flush=True)
            continue

        km = sum_running_km(activities)
        upsert_metric(target_date, strava_km=km)
        print(f"{target_date}: {km:.2f} km", flush=True)

        # Rate limit: 100 requests per 15 minutes = ~1 every 10 seconds
        if i % 80 == 79:
            print("Rate limit pause (120s)...", flush=True)
            time.sleep(120)
        else:
            time.sleep(10)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
        backfill(days)
    else:
        # Default: scrape yesterday
        yesterday = date.today() - timedelta(days=1)
        km = scrape_date(yesterday)
        print(f"Strava {yesterday}: {km:.2f} km")
