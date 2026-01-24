"""GitHub scraper - fetches commit count for a given day."""

import os
import sys
import time
import requests
from datetime import date, timedelta
from db import upsert_metric


def get_contributions_for_date(token: str, username: str, target_date: date) -> int:
    """Fetch contribution count for a specific date using GraphQL API."""
    # GraphQL query for contribution calendar
    query = """
    query($username: String!, $from: DateTime!, $to: DateTime!) {
        user(login: $username) {
            contributionsCollection(from: $from, to: $to) {
                contributionCalendar {
                    totalContributions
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

    # GitHub expects ISO format with time
    from_date = f"{target_date}T00:00:00Z"
    to_date = f"{target_date}T23:59:59Z"

    response = requests.post(
        "https://api.github.com/graphql",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "query": query,
            "variables": {
                "username": username,
                "from": from_date,
                "to": to_date,
            },
        },
    )
    response.raise_for_status()
    data = response.json()

    if "errors" in data:
        raise Exception(f"GraphQL error: {data['errors']}")

    # Extract the contribution count for the specific date
    calendar = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            if day["date"] == target_date.isoformat():
                return day["contributionCount"]

    return 0


def scrape_date(target_date: date) -> int:
    """Scrape and store GitHub data for a specific date."""
    token = os.environ["GITHUB_TOKEN"]
    username = os.environ["GITHUB_USERNAME"]

    commits = get_contributions_for_date(token, username, target_date)
    upsert_metric(target_date, github_commits=commits)
    return commits


def backfill(days: int = 365) -> None:
    """Backfill historical data."""
    token = os.environ["GITHUB_TOKEN"]
    username = os.environ["GITHUB_USERNAME"]
    today = date.today()

    # GitHub GraphQL can fetch a year at once, so do it efficiently
    from_date = today - timedelta(days=days)
    to_date = today - timedelta(days=1)

    query = """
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

    response = requests.post(
        "https://api.github.com/graphql",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "query": query,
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
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            day_date = date.fromisoformat(day["date"])
            commits = day["contributionCount"]
            upsert_metric(day_date, github_commits=commits)
            print(f"{day_date}: {commits} contributions")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
        backfill(days)
    else:
        # Default: scrape yesterday
        yesterday = date.today() - timedelta(days=1)
        commits = scrape_date(yesterday)
        print(f"GitHub {yesterday}: {commits} contributions")
