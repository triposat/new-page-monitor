# /// script
# requires-python = ">=3.12"
# dependencies = ["requests>=2.32,<3"]
# ///
import json, os, re, sys, textwrap, time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

SITE = os.environ["SITE_URL"]                   # the listing page, e.g. https://example.com/changelog
SELECT = ["^/blog/", "^/changelog", "^/docs"]   # the sections to watch, as regex on the URL path
EXCLUDE = ["/tag/", "/page/[0-9]+", "^/search"]
STATE = Path("state.json")
MIN_RATIO = 0.5                                 # fail the run if the list shrinks below half
HEADERS = {"Authorization": f"Bearer {os.environ['DECODO_API_KEY']}"}


def call(endpoint, payload):
    for wait in (5, 10, 20, 0):  # retry 429, 500, 502, 524, and Decodo's 613 (failed to scrape)
        r = requests.post(f"https://data.decodo.com/v1/{endpoint}", headers=HEADERS, json=payload, timeout=(10, 180))
        if r.status_code not in (429, 500, 502, 524, 613) or not wait:
            break
        time.sleep(wait)
    if r.status_code != 200:
        raise RuntimeError(f"/{endpoint} returned {r.status_code}: {r.text[:200]}")
    return r.json()["results"][0]


def map_site():
    res = call("map", {"url": SITE, "sitemap": "include", "select_paths": SELECT, "exclude_paths": EXCLUDE})
    return {clean(link["url"]) for link in res["content"]["links"]}, res["sitemap_status"]


TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|ref$)")


def clean(url):
    s = urlsplit(url.strip())
    path = re.sub(r"/index\.html?$", "", s.path).rstrip("/") or "/"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(s.query) if not TRACKING.match(k)))
    return urlunsplit(("https", s.netloc.lower(), path, query, ""))


def run_problems(saved, urls, sitemap_status):
    problems = []
    if not urls:
        problems.append("/map returned 0 URLs")
    if sitemap_status != saved["sitemap_status"]:
        problems.append(f"sitemap_status changed from {saved['sitemap_status']} to {sitemap_status}")
    if len(urls) < MIN_RATIO * saved["count"]:  # compare with the previous run's count
        problems.append(f"URL count fell from {saved['count']} to {len(urls)}")
    return problems


def compare(saved, urls):
    return sorted(urls - saved["pages"].keys())  # URLs the saved list doesn't have yet


def summarize(url):
    for pool in ("standard", "premium"):  # lower-cost pool first, premium as the fallback
        try:
            res = call("scrape", {"url": url, "markdown": True, "main_content": True, "proxy_pool": pool})
        except (RuntimeError, requests.RequestException):
            continue
        if res["status_code"] in (404, 410):  # the page was removed: list only its URL
            break
        if res["status_code"] != 200:
            continue
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", res["content"])  # remove images, keep link text
        lines = [re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", l).strip() for l in text.splitlines()]
        prose = [l for l in lines if len(l) > 60 and l.endswith((".", "!", "?", ":")) and not l.startswith(("#", "|", "-", "*", ">"))]
        if not prose:  # no readable text yet: try the next pool
            continue
        section = {p.lower() for p in urlsplit(url).path.split("/")}  # skip an H1 like "Changelog"
        heads = [l.lstrip("# ") for l in lines[:lines.index(prose[0])] if l.startswith(("# ", "## "))]
        slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").capitalize()
        title = next((h for h in heads if h.lower() not in section), slug)  # the heading above the text, or the URL slug
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(prose[:2]))
        print(f"scraped {url} ({pool} pool)")
        return title, textwrap.shorten(" ".join(sentences[:2]), 280, placeholder="…")
    return "", ""


def slack(text, blocks=None):
    hook = os.environ.get("SLACK_WEBHOOK_URL")
    body = {"text": text, "blocks": blocks} if blocks else {"text": text}
    if hook:
        requests.post(hook, json=body, timeout=15).raise_for_status()
    else:
        print(json.dumps(body, indent=1))


def section(text):
    esc = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return {"type": "section", "text": {"type": "mrkdwn", "text": esc}}


def main():
    host = urlsplit(SITE).netloc
    saved = json.loads(STATE.read_text()) if STATE.exists() else None
    try:
        urls, sitemap_status = map_site()
    except Exception as e:
        slack(f":warning: {host}: /map failed, saved list kept. {e}")
        sys.exit(1)

    if saved is None:  # first run: save the list, send one message, no per-page alerts
        pages = {u: str(date.today()) for u in sorted(urls)}
        STATE.write_text(json.dumps({"sitemap_status": sitemap_status, "count": len(urls), "pages": pages}, indent=1))
        return slack(f":eyes: Now watching {len(urls)} pages on {host} (sitemap: {sitemap_status}).")

    if problems := run_problems(saved, urls, sitemap_status):
        slack(f":warning: {host}: run looks broken, saved list kept. " + "; ".join(problems))
        sys.exit(1)

    new = compare(saved, urls)
    print(f"{len(urls)} URLs, {len(new)} new")

    if new:
        headline = f"{len(new)} new page{'s' * (len(new) != 1)} on {host}"
        blocks = [section(f"*{headline}*")]
        for u in new[:10]:
            title, excerpt = summarize(u)
            blocks.append(section("\n".join(x for x in (f"*{title}*" if title else "", u, excerpt) if x)))
        if len(new) > 10:
            blocks.append(section(f"and {len(new) - 10} more"))
        slack(headline, blocks)

    pages = saved["pages"] | {u: str(date.today()) for u in new}  # keep every URL seen so far
    state = {"sitemap_status": sitemap_status, "count": len(urls), "pages": dict(sorted(pages.items()))}
    if state != saved:
        STATE.write_text(json.dumps(state, indent=1))


main()
