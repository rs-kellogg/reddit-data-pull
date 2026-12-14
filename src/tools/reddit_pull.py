###############################################################################
# REDDIT PULL ENGINE
# Purpose: Pull Reddit posts/comments from the Arctic Shift archive API.
#
# Adapted from Li's standalone reddit/reddit_pull.py (left untouched in the
# repo's reddit/ folder for reference). Changes from that script:
#   - Module-level code is now functions with arguments, so the Streamlit UI
#     (app_five.py -> queue -> reddit_worker.py) can pass in the form values.
#   - HTTP goes through `requests` instead of shelling out to `curl`.
#   - Arctic Shift's JSON-level errors ({"data": null, "error": "Timeout..."})
#     are treated like HTTP failures and retried with backoff.
#   - A failed search no longer kills the whole pull: the records collected
#     so far are kept and a warning is returned for the UI to show.
#   - TARGET is the cap PER SEARCH (each type x subreddit x keyword combo),
#     rather than also capping the final combined file at TARGET.
#   - A paging guard stops the loop if the "before" cursor stops moving.
#   - HTTP 429 (rate limited) waits for X-RateLimit-Reset before retrying.
#   - Pulls run in the background worker (reddit_worker.py), one at a time for
#     the whole server, not inside the student's Streamlit session.
#
# No OpenAI calls here, so nothing in this module touches token_tracker.
###############################################################################

import csv
import io
import time
from datetime import datetime, timezone

import requests

BASE_URL = "https://arctic-shift.photon-reddit.com/api"

# Li's guidance: leave the page size at 10. Larger pages make Arctic Shift's
# keyword searches time out more often.
PAGE_SIZE = 10

MAX_RETRIES = 5
REQUEST_TIMEOUT_SECONDS = 45
PAUSE_BETWEEN_PAGES_SECONDS = 1

# Arctic Shift has no fixed published rate limit ("calculated dynamically based
# on server load and request complexity"). When it does rate-limit us it returns
# HTTP 429 with an X-RateLimit-Reset header (seconds until reset); we wait that
# long instead of the normal 5/10/15/20s backoff. Every student's pull comes
# from the same server IP, which is why pulls run one at a time through the
# queue (reddit_worker.py) rather than directly from each Streamlit session.
RATE_LIMIT_DEFAULT_WAIT = 60
RATE_LIMIT_MAX_WAIT = 300

VALID_TYPES = ("posts", "comments")

FIELDS = [
    "type", "id", "subreddit", "keyword", "author",
    "date", "created_utc", "score", "text", "url",
]


class SearchFailed(Exception):
    """Raised when a single page request still fails after every retry."""


def parse_list(raw):
    """'baseball, r/mlb ,  ' -> ['baseball', 'mlb']. Strips a leading 'r/'
    so students can paste subreddit names either way; de-duplicates while
    keeping order."""
    items = []
    for part in (raw or "").split(","):
        item = part.strip()
        if item.lower().startswith("r/"):
            item = item[2:].strip()
        if item and item not in items:
            items.append(item)
    return items


def build_params(kind, subreddit, keyword, after, before=None, end=None):
    """Query params for one page. Posts search on `query` (title + body);
    comments search on `body`. `before` (an epoch cursor used for paging)
    takes priority over `end` (the student's optional end date)."""
    if kind not in VALID_TYPES:
        raise ValueError(f"Unknown type: {kind}")
    params = {
        "subreddit": subreddit,
        "sort": "desc",
        "limit": PAGE_SIZE,
        "after": after,
    }
    if keyword:
        params["query" if kind == "posts" else "body"] = keyword
    if before is not None:
        params["before"] = before
    elif end:
        params["before"] = end
    return params


def rate_limit_wait(resp):
    """Seconds to wait after a 429 (rate limited). Arctic Shift sends
    X-RateLimit-Reset = seconds until the limit resets. Falls back to
    RATE_LIMIT_DEFAULT_WAIT if the header is missing or unreadable, and never
    waits longer than RATE_LIMIT_MAX_WAIT."""
    raw = (getattr(resp, "headers", None) or {}).get("X-RateLimit-Reset")
    try:
        seconds = int(float(raw)) + 1
    except (TypeError, ValueError):
        seconds = RATE_LIMIT_DEFAULT_WAIT
    return max(1, min(seconds, RATE_LIMIT_MAX_WAIT))


def fetch_page(kind, params, session=None, sleep=time.sleep, log=print):
    """Fetch one page, retrying on HTTP errors, network errors, and Arctic
    Shift's JSON-level errors. Returns the list in "data" (possibly empty).
    Raises SearchFailed after MAX_RETRIES attempts."""
    http = session or requests
    url = f"{BASE_URL}/{kind}/search"
    last_error = ""

    for attempt in range(MAX_RETRIES):
        try:
            resp = http.get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
            try:
                payload = resp.json()
            except ValueError:
                payload = None

            if resp.status_code == 200 and isinstance(payload, dict) and payload.get("data") is not None:
                return payload["data"]

            api_error = payload.get("error") if isinstance(payload, dict) else None
            last_error = f"HTTP {resp.status_code}: {api_error or resp.text[:100]}"
            wait = rate_limit_wait(resp) if resp.status_code == 429 else None
        except requests.RequestException as e:
            last_error = f"{type(e).__name__}: {e}"
            wait = None

        if attempt < MAX_RETRIES - 1:
            wait = wait if wait is not None else 5 * (attempt + 1)
            log(f"Retry {attempt + 1}/{MAX_RETRIES} in {wait}s ({last_error})")
            sleep(wait)
        else:
            log(f"Giving up after {MAX_RETRIES} attempts ({last_error})")

    raise SearchFailed(last_error)


def clean_record(x, kind, keyword):
    """Extract the fields we keep from one Arctic Shift record. Returns None
    for AutoModerator and for removed/deleted/empty text. (Same rules as Li's
    script.)"""
    text = (
        (x.get("title") or "") + "\n" + (x.get("selftext") or "")
        if kind == "posts" else x.get("body") or ""
    ).strip()

    if x.get("author") == "AutoModerator":
        return None
    if text in ("", "[removed]", "[deleted]"):
        return None

    post_id = (
        x["id"] if kind == "posts"
        else (x.get("link_id") or "").removeprefix("t3_")
    )

    url = f"https://reddit.com/r/{x['subreddit']}/comments/{post_id}"
    if kind == "comments":
        url += f"/_/{x['id']}"

    return {
        "type": kind,
        "id": x["id"],
        "subreddit": x["subreddit"],
        "keyword": keyword,
        "author": x.get("author"),
        "date": datetime.fromtimestamp(x["created_utc"], timezone.utc).isoformat(),
        "created_utc": x["created_utc"],
        "score": x.get("score"),
        "text": text,
        "url": url,
    }


def search(kind, subreddit, keyword, target, after, end=None,
           session=None, sleep=time.sleep, log=print, on_page=None):
    """Page backwards through one (type, subreddit, keyword) search until
    `target` usable records are found or results run out.

    Returns (records, warning). warning is None on success, or a message if
    the search stopped early because Arctic Shift kept failing -- in that case
    the records collected before the failure are still returned."""
    found = []
    before = None

    while len(found) < target:
        params = build_params(kind, subreddit, keyword, after, before=before, end=end)
        try:
            batch = fetch_page(kind, params, session=session, sleep=sleep, log=log)
        except SearchFailed as e:
            warning = (
                f"{kind} in r/{subreddit} for '{keyword or '(any)'}' stopped early after "
                f"{len(found)} records: {e}"
            )
            return found[:target], warning

        if not batch:
            break

        for x in batch:
            record = clean_record(x, kind, keyword)
            if record is not None:
                found.append(record)

        new_before = min(x["created_utc"] for x in batch)
        if before is not None and new_before >= before:
            break  # cursor isn't moving -- avoid an endless loop
        before = new_before

        if on_page:
            on_page(min(len(found), target))
        sleep(PAUSE_BETWEEN_PAGES_SECONDS)

    return found[:target], None


def pull(subreddits, keywords, types, target, after, end=None,
         session=None, sleep=time.sleep, log=print, on_progress=None):
    """Run every (type x subreddit x keyword) search, then de-duplicate and
    sort newest first.

    An empty keywords list means "no keyword filter" (one search per
    subreddit/type). on_progress(done_searches, total_searches, label,
    records_in_this_search) is called as the pull advances, for a progress bar.

    Returns (records, warnings)."""
    keyword_list = list(keywords) or [""]
    combos = [(k, s, w) for k in types for s in subreddits for w in keyword_list]
    rows, warnings = [], []

    for i, (kind, subreddit, keyword) in enumerate(combos):
        label = f"{kind} · r/{subreddit} · '{keyword or '(any)'}'"
        log(f"Searching {label}")

        def _on_page(n, _i=i, _label=label):
            if on_progress:
                on_progress(_i, len(combos), _label, n)

        _on_page(0)
        found, warning = search(
            kind, subreddit, keyword, target, after, end=end,
            session=session, sleep=sleep, log=log, on_page=_on_page,
        )
        rows.extend(found)
        if warning:
            warnings.append(warning)

    if on_progress:
        on_progress(len(combos), len(combos), "Done", 0)

    unique = {(r["type"], r["id"]): r for r in rows}
    results = sorted(unique.values(), key=lambda r: r["created_utc"], reverse=True)
    return results, warnings


def to_csv_bytes(records):
    """CSV with the same columns and encoding (utf-8-sig, so Excel opens it
    cleanly) as Li's script."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue().encode("utf-8-sig")
