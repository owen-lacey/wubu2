"""Shared database utilities for all scrapers."""

import os
from datetime import date
from decimal import Decimal
from dotenv import load_dotenv
from supabase import create_client, Client

# Load .env file for local development
load_dotenv()


def get_supabase_client() -> Client:
    """Create and return a Supabase client."""
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_KEY"]
    return create_client(url, key)


def upsert_metric(
    metric_date: date,
    lastfm_hours: float | None = None,
    strava_km: float | None = None,
    github_commits: int | None = None,
    bluesky_posts: int | None = None,
) -> None:
    """Upsert a single day's metrics to the database."""
    client = get_supabase_client()

    data = {"date": metric_date.isoformat()}

    if lastfm_hours is not None:
        data["lastfm_hours"] = round(lastfm_hours, 2)
    if strava_km is not None:
        data["strava_km"] = round(strava_km, 2)
    if github_commits is not None:
        data["github_commits"] = github_commits
    if bluesky_posts is not None:
        data["bluesky_posts"] = bluesky_posts

    client.table("daily_metrics").upsert(data, on_conflict="date").execute()
