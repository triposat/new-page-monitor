# new-page-monitor

A scheduled job that posts to Slack when a website adds new pages. Each run lists the site's URLs with the [Decodo Web Data API](https://decodo.com/web-data-api) `/map` endpoint, compares them with the list from the previous run, and fetches only the new pages with `/scrape`, so each alert lists up to 10 new pages, each with a title and a 2-sentence excerpt.

A run that looks broken (0 URLs, a changed `sitemap_status`, or fewer than half as many URLs as the previous run) fails and keeps the saved list, so a sitemap change isn't reported as new pages. If the warning is real, set `sitemap_status` and `count` in `state.json` (or `sites/<name>/state.json`) to the new values in the warning, and commit the change. The first run saves the list and sends 1 "Now watching" message. The saved list keeps every URL the monitor has seen, so a page that leaves the listing page is never reported as new a second time.

## Quickstart

You need [uv](https://docs.astral.sh/uv/), a [Decodo Web Data API key](https://dev.to/decodo_official/how-to-make-your-first-web-data-api-request-ool) from the [free plan](https://decodo.com/web-data-api/pricing), and a Slack [incoming webhook](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/). First, set `SELECT` in `monitor.py` to the sections you watch (see [Tune it for your site](#tune-it-for-your-site)).

```bash
export SITE_URL=https://example.com/changelog DECODO_API_KEY=YOUR_API_KEY
export SLACK_WEBHOOK_URL=YOUR_WEBHOOK_URL   # optional on a first try
uv run monitor.py
```

`uv run` reads the dependency header at the top of `monitor.py` and installs Python 3.12+ and `requests` if needed.

Without `SLACK_WEBHOOK_URL`, the script prints the Slack message as JSON to the terminal. The first run saves `state.json`, and later runs report new pages. To see an alert without waiting for a new page, delete 1 line from the middle of the `pages` object in `state.json` and run it again.

## Run it on a server

Cron doesn't load your shell profile. Set the variables in the cron line, call uv by its full path, and run it in the repo folder, where `state.json` is saved:

```text
17 7 * * * cd /srv/new-page-monitor && SITE_URL=https://example.com/changelog DECODO_API_KEY=YOUR_API_KEY SLACK_WEBHOOK_URL=YOUR_WEBHOOK_URL "$HOME"/.local/bin/uv run monitor.py >> monitor.log 2>&1
```

Failed runs then show up in `monitor.log`. For several sites, give each site its own folder and cron line, and point `uv run` at the same `monitor.py`, so each site keeps its own `state.json`.

## Run it on GitHub Actions

1. Create your own copy with **Use this template**, and keep it private: a monitor that finds no new pages makes no commits, and GitHub disables scheduled workflows in public repos after 60 days without activity.
2. Go to **Settings** > **Secrets and variables** > **Actions** and add `DECODO_API_KEY` and `SLACK_WEBHOOK_URL` as secrets, and `SITE_URL` on the **Variables** tab.
3. Push your changes without the `state.json` from a local test, and start the workflow once from the **Actions** tab with **Run workflow**. It commits `state.json` to the repo after each run that changes it. The commit goes straight to the default branch, so that branch must accept pushes from GitHub Actions. If that push fails, the list isn't saved, and the next run repeats the same alert. A quiet Slack channel means no new pages, and failed runs appear in the **Actions** tab.

The workflow runs daily at 07:17 UTC. GitHub can delay scheduled runs or drop them, so for alerts within 1 hour, run the script as a cron job on a server, or have an external scheduler trigger the workflow through GitHub's [workflow dispatch API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event).

## Watch several sites

1. List 1 listing page per line in `sites.txt`, for example `https://example.com/changelog`. Every site uses the same `SELECT` and `EXCLUDE`. `SELECT` can hold several patterns, such as `["^/blog/", "^/news/"]`, so one list can cover all your sites.
2. Add `DECODO_API_KEY` and `SLACK_WEBHOOK_URL` as repository secrets. `SITE_URL` isn't needed.
3. In the **Actions** tab, disable the **new-page-monitor** workflow (`monitor.yml`), and start **new-page-monitor-sites** (`monitor-sites.yml`) once with **Run workflow**.

`monitor-sites.yml` runs daily at 07:37 UTC. It runs `monitor.py` once per site, each in its own `sites/<name>/` folder with its own `state.json`, and commits all the lists in 1 commit. If 1 site fails, the others still run and keep their lists, and the run is marked as failed in the **Actions** tab. For a site with no new pages, each run makes only 1 `/map` call, [billed](https://help.decodo.com/docs/web-data-api-billing) as 1 request for the page and 1 for its sitemap.

## Tune it for your site

- Set `SELECT` in `monitor.py` to the sections you watch, such as `["^/news/"]`. If a first run reports 0 pages, check that `SELECT` matches the site's paths, then delete `state.json` and run it again. Do the same whenever you change `SITE_URL`, `SELECT`, or `EXCLUDE` later.
- `SELECT` and `EXCLUDE` are regular expressions on the URL path. Add the site's archive and pagination pattern to `EXCLUDE`.
- After the first run, search `state.json` for the 3 newest posts on the listing page. The list is sorted by URL, not by date. If a newer page isn't in the list, set `SITE_URL` to the page that links to it.
