"""Bluesky scraper - fetches post count for a given day."""

import os
import sys
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import date, datetime, timedelta, timezone
from .db import upsert_metric


API = "https://public.api.bsky.app/xrpc"
TIMEOUT = 30

_http = requests.Session()
_http.mount(
    "https://",
    HTTPAdapter(
        max_retries=Retry(
            total=5,
            backoff_factor=2,  # 0s, 4s, 8s, 16s, 32s
            status_forcelist=(429, 500, 502, 503, 504),
            respect_retry_after_header=True,
        )
    ),
)


def get_posts_for_date(actor: str, target_date: date) -> int:
    """Fetch post count for a specific date (public API, no login)."""
    start_of_day = datetime.combine(target_date, datetime.min.time(), tzinfo=timezone.utc)
    end_of_day = datetime.combine(target_date, datetime.max.time(), tzinfo=timezone.utc)

    post_count = 0
    cursor = None

    while True:
        params = {"actor": actor, "limit": 100}
        if cursor:
            params["cursor"] = cursor

        response = _http.get(
            f"{API}/app.bsky.feed.getAuthorFeed", params=params, timeout=TIMEOUT
        )
        response.raise_for_status()
        data = response.json()

        feed = data.get("feed", [])
        if not feed:
            break

        for item in feed:
            # Reposts and the pinned post carry a "reason"; only count original posts
            if item.get("reason"):
                continue

            created_at_str = item.get("post", {}).get("record", {}).get("createdAt", "")
            if not created_at_str:
                continue

            try:
                created_at = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
            except ValueError:
                continue

            if start_of_day <= created_at <= end_of_day:
                post_count += 1
            elif created_at < start_of_day:
                # Posts are in reverse chronological order, so we can stop
                return post_count

        cursor = data.get("cursor")
        if not cursor:
            break

    return post_count


def scrape_dates(target_dates: list[date]) -> None:
    """Scrape and store Bluesky data for several dates."""
    actor = os.environ["BLUESKY_IDENTIFIER"]
    for target_date in target_dates:
        posts = get_posts_for_date(actor, target_date)
        upsert_metric(target_date, bluesky_posts=posts)


def scrape_date(target_date: date) -> int:
    """Scrape and store Bluesky data for a specific date."""
    actor = os.environ["BLUESKY_IDENTIFIER"]
    posts = get_posts_for_date(actor, target_date)
    upsert_metric(target_date, bluesky_posts=posts)
    return posts


def backfill(days: int = 365) -> None:
    """Backfill historical data."""
    actor = os.environ["BLUESKY_IDENTIFIER"]
    today = date.today()

    for i in range(days):
        target_date = today - timedelta(days=i + 1)
        posts = get_posts_for_date(actor, target_date)
        upsert_metric(target_date, bluesky_posts=posts)
        print(f"{target_date}: {posts} posts", flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
        backfill(days)
    else:
        # Default: scrape yesterday
        yesterday = date.today() - timedelta(days=1)
        posts = scrape_date(yesterday)
        print(f"Bluesky {yesterday}: {posts} posts")
