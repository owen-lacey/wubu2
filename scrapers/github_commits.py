"""GitHub scraper - fetches commit count for a given day."""

import os
import sys
import requests
from datetime import date, timedelta
from .db import upsert_metric

# Commits count towards the date they were authored, but only show up once
# pushed (or merged to the default branch), which can be days later. The daily
# job re-checks this many days so late arrivals get picked up.
RECHECK_DAYS = 30

CONTRIBUTIONS_QUERY = """
query($username: String!, $from: DateTime!, $to: DateTime!) {
    user(login: $username) {
        contributionsCollection(from: $from, to: $to) {
            contributionCalendar {
                weeks {
                    contributionDays {
                        date
                        contributionCount
                    }
                }
            }
        }
    }
}
"""


def get_contributions_for_range(
    token: str, username: str, from_date: date, to_date: date
) -> dict[date, int]:
    """Fetch contribution counts for each day in [from_date, to_date] (max one year)."""
    response = requests.post(
        "https://api.github.com/graphql",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "query": CONTRIBUTIONS_QUERY,
            "variables": {
                "username": username,
                "from": f"{from_date}T00:00:00Z",
                "to": f"{to_date}T23:59:59Z",
            },
        },
    )
    response.raise_for_status()
    data = response.json()

    if "errors" in data:
        raise Exception(f"GraphQL error: {data['errors']}")

    calendar = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    counts = {}
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            day_date = date.fromisoformat(day["date"])
            if from_date <= day_date <= to_date:
                counts[day_date] = day["contributionCount"]
    return counts


def scrape_range(from_date: date, to_date: date) -> dict[date, int]:
    """Scrape and store GitHub data for every day in [from_date, to_date]."""
    token = os.environ["GH_PAT"]
    username = os.environ["GH_USERNAME"]

    counts = get_contributions_for_range(token, username, from_date, to_date)
    for day_date, commits in sorted(counts.items()):
        upsert_metric(day_date, github_commits=commits)
    return counts


def scrape_date(target_date: date) -> int:
    """Scrape and store GitHub data for a specific date."""
    return scrape_range(target_date, target_date).get(target_date, 0)


def scrape_recent(days: int = RECHECK_DAYS) -> dict[date, int]:
    """Re-scrape the last `days` days, ending yesterday."""
    yesterday = date.today() - timedelta(days=1)
    return scrape_range(yesterday - timedelta(days=days - 1), yesterday)


def backfill(days: int = 365) -> None:
    """Backfill historical data."""
    for day_date, commits in sorted(scrape_recent(days).items()):
        print(f"{day_date}: {commits} contributions")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
        backfill(days)
    else:
        # Default: re-check the last RECHECK_DAYS days
        for day_date, commits in sorted(scrape_recent().items()):
            print(f"GitHub {day_date}: {commits} contributions")
