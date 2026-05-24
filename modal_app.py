import modal
from datetime import date, timedelta

app = modal.App("wubu2")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("scrapers")
)

secret = modal.Secret.from_name("wubu2-secrets")


def _dates_to_scrape() -> list[date]:
    yesterday = date.today() - timedelta(days=1)
    return [yesterday - timedelta(days=i) for i in range(3)]


@app.function(schedule=modal.Cron("0 6 * * *"), image=image, secrets=[secret])
def scrape_strava():
    from scrapers.strava import scrape_date
    for d in _dates_to_scrape():
        scrape_date(d)


@app.function(schedule=modal.Cron("0 8 * * *"), image=image, secrets=[secret])
def scrape_lastfm():
    from scrapers.lastfm import scrape_date
    for d in _dates_to_scrape():
        scrape_date(d)


@app.function(schedule=modal.Cron("0 10 * * *"), image=image, secrets=[secret])
def scrape_github():
    from scrapers.github_commits import scrape_date
    for d in _dates_to_scrape():
        scrape_date(d)


@app.function(schedule=modal.Cron("0 12 * * *"), image=image, secrets=[secret])
def scrape_bluesky():
    from scrapers.bluesky import scrape_date
    for d in _dates_to_scrape():
        scrape_date(d)
