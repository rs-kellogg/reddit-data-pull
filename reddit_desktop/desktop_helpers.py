###############################################################################
# REDDIT DESKTOP APP - HELPERS (no GUI code here, so it is easy to test)
#
# The actual pulling is done by src/tools/reddit_pull.py, the same engine the
# classroom app's worker uses. This file only has the small pieces the desktop
# window needs around it: checking the form, building a file name, and a
# "sleep" that can be interrupted by the Cancel button.
###############################################################################

import threading
from datetime import date, datetime

# The desktop app runs on each student's own computer (its own internet
# address), so it does not need the classroom app's shared queue. These caps
# just keep a single pull to a reasonable length.
MAX_RECORDS_PER_SEARCH = 500
MAX_SEARCHES = 10
DEFAULT_RECORDS = 200
DEFAULT_LOOKBACK_DAYS = 30


class Cancelled(Exception):
    """Raised inside the pull when the student clicks Cancel."""


class CancelToken:
    """Shared between the window and the background pull. The pull's sleep()
    and progress callbacks check it, so Cancel takes effect within a moment
    even during a long retry wait."""

    def __init__(self):
        self._event = threading.Event()

    def cancel(self):
        self._event.set()

    @property
    def cancelled(self):
        return self._event.is_set()

    def check(self):
        if self._event.is_set():
            raise Cancelled()

    def sleep(self, seconds):
        # Event.wait returns True as soon as cancel() is called.
        if self._event.wait(timeout=seconds):
            raise Cancelled()


def parse_date(text, field_name, required=True):
    """'2026-10-01' -> date. Returns (date_or_None, error_or_None)."""
    text = (text or "").strip()
    if not text:
        if required:
            return None, f"{field_name} is required (format YYYY-MM-DD)."
        return None, None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date(), None
    except ValueError:
        return None, f"{field_name} must look like 2026-10-01 (YYYY-MM-DD)."


def validate(subreddits, keywords, types, start_text, end_text, target_text, today=None):
    """Check the form. Returns (settings_dict, errors_list). settings_dict is
    only meaningful when errors_list is empty."""
    today = today or date.today()
    errors = []

    if not subreddits:
        errors.append("Enter at least one subreddit.")
    if not types:
        errors.append("Tick Posts, Comments, or both.")

    start, err = parse_date(start_text, "Start date")
    if err:
        errors.append(err)
    elif start > today:
        errors.append("Start date can't be in the future.")

    end, err = parse_date(end_text, "End date", required=False)
    if err:
        errors.append(err)
    elif start and end and end <= start:
        errors.append("End date must be after the start date.")

    try:
        target = int(str(target_text).strip())
        if not 1 <= target <= MAX_RECORDS_PER_SEARCH:
            raise ValueError
    except ValueError:
        target = None
        errors.append(f"Max records per search must be a whole number from 1 to {MAX_RECORDS_PER_SEARCH}.")

    n_searches = len(types) * len(subreddits) * max(len(keywords), 1)
    if n_searches > MAX_SEARCHES:
        errors.append(
            f"That's {n_searches} separate searches (types × subreddits × keywords). "
            f"The limit is {MAX_SEARCHES} — use fewer subreddits or keywords."
        )

    settings = {
        "subreddits": subreddits,
        "keywords": keywords,
        "types": types,
        "target": target,
        "after": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
    }
    return settings, errors


def default_filename(subreddits, keywords, now=None):
    """reddit_<subs>_<keywords>_<YYYYmmdd_HHMMSS>.csv, safe on Mac and Windows."""
    now = now or datetime.now()

    def _slug(items):
        joined = "-".join(items) if items else "any"
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in joined)
        return safe[:40]

    return f"reddit_{_slug(subreddits)}_{_slug(keywords)}_{now.strftime('%Y%m%d_%H%M%S')}.csv"


def summary_text(records):
    posts = sum(r["type"] == "posts" for r in records)
    comments = sum(r["type"] == "comments" for r in records)
    return f"Collected {len(records)} records ({posts} posts, {comments} comments)."
