"""Bluesky scraper - fetches post count for a given day."""

import os
import sys
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import date, datetime, timedelta, timezone
from .db import upsert_metric


_http = requests.Session()
_http.mount(
    "https://",
    HTTPAdapter(
        max_retries=Retry(
            total=5,
            backoff_factor=2,  # 0s, 4s, 8s, 16s, 32s
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=None,  # retry POST (createSession) too
            respect_retry_after_header=True,
        )
    ),
)
TIMEOUT = 30


def create_session(identifier: str, password: str) -> dict:
    """Create authenticated session with Bluesky."""
    response = _http.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": identifier, "password": password},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def get_posts_for_date(session: dict, target_date: date) -> int:
    """Fetch post count for a specific date."""
    did = session["did"]
    access_token = session["accessJwt"]

    # Define the date range
    start_of_day = datetime.combine(target_date, datetime.min.time(), tzinfo=timezone.utc)
    end_of_day = datetime.combine(target_date, datetime.max.time(), tzinfo=timezone.utc)

    post_count = 0
    cursor = None

    while True:
        params = {
            "actor": did,
            "limit": 100,
        }
        if cursor:
            params["cursor"] = cursor

        response = _http.get(
            "https://bsky.social/xrpc/app.bsky.feed.getAuthorFeed",
            headers={"Authorization": f"Bearer {access_token}"},
            params=params,
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

        feed = data.get("feed", [])
        if not feed:
            break

        for item in feed:
            post = item.get("post", {})
            record = post.get("record", {})
            created_at_str = record.get("createdAt", "")

            if not created_at_str:
                continue

            # Parse the timestamp
            try:
                created_at = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
            except ValueError:
                continue

            # Check if post is within our target date
            if start_of_day <= created_at <= end_of_day:
                # Only count original posts, not reposts
                if post.get("author", {}).get("did") == did:
                    post_count += 1
            elif created_at < start_of_day:
                # Posts are in reverse chronological order, so we can stop
                return post_count

        cursor = data.get("cursor")
        if not cursor:
            break

    return post_count


def scrape_dates(target_dates: list[date]) -> None:
    """Scrape several dates, logging in only once."""
    identifier = os.environ["BLUESKY_IDENTIFIER"]
    password = os.environ["BLUESKY_APP_PASSWORD"]

    session = create_session(identifier, password)
    for target_date in target_dates:
        posts = get_posts_for_date(session, target_date)
        upsert_metric(target_date, bluesky_posts=posts)


def scrape_date(target_date: date) -> int:
    """Scrape and store Bluesky data for a specific date."""
    identifier = os.environ["BLUESKY_IDENTIFIER"]
    password = os.environ["BLUESKY_APP_PASSWORD"]

    session = create_session(identifier, password)
    posts = get_posts_for_date(session, target_date)
    upsert_metric(target_date, bluesky_posts=posts)
    return posts


def backfill(days: int = 365) -> None:
    """Backfill historical data."""
    identifier = os.environ["BLUESKY_IDENTIFIER"]
    password = os.environ["BLUESKY_APP_PASSWORD"]

    session = create_session(identifier, password)
    today = date.today()

    for i in range(days):
        target_date = today - timedelta(days=i + 1)
        posts = get_posts_for_date(session, target_date)
        upsert_metric(target_date, bluesky_posts=posts)
        print(f"{target_date}: {posts} posts", flush=True)

        # Re-auth periodically (session expires)
        if i % 100 == 99:
            session = create_session(identifier, password)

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
