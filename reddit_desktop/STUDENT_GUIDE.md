# Reddit Data Pull — desktop app: student guide

This app collects Reddit posts and comments by subreddit, keyword, and date
range, and saves them as a CSV you can open in Excel. Nothing else needs to be
installed.

> **If anything below doesn't work, don't troubleshoot.** Use the
> **Reddit Data Pull** page in the class app instead. It does the same thing.

---

## 1. Download the right file

| Your computer | File to download |
|---|---|
| Mac with Apple chip (M1, M2, M3, M4…) | `Reddit-Data-Pull-Mac-AppleSilicon.zip` |
| Older Intel Mac (before late 2020) | `Reddit-Data-Pull-Mac-Intel.zip` |
| Windows | `Reddit-Data-Pull-Windows.exe` |

Not sure which Mac you have? Apple menu  → **About This Mac**. "Chip: Apple M…"
means Apple chip. "Processor: Intel…" means Intel.

## 2. Open it the first time

Your computer will warn you that it can't verify the developer. That's
expected for class software. You only have to allow it once.

### Mac

1. Double-click the downloaded `.zip`. A **Reddit Data Pull** app appears.
   (Optional: drag it into your **Applications** folder.)
2. Double-click **Reddit Data Pull**. A message says it can't be opened or
   can't be verified. Click **Done** (or **OK**).
3. Open **System Settings → Privacy & Security**, scroll down, and click
   **Open Anyway** next to "Reddit Data Pull was blocked…".
4. Click **Open Anyway** again and enter your Mac password if asked.

On older macOS versions you can instead **right-click** the app → **Open** →
**Open**.

### Windows

1. Double-click `Reddit-Data-Pull-Windows.exe`.
2. If you see **"Windows protected your PC"**, click **More info**, then
   **Run anyway**.
3. If your antivirus quarantines the file, use the class app instead.

From then on it opens with a normal double-click.

## 3. Pull data

1. **Subreddits:** for example `baseball` or `baseball, mlb` (no `r/`).
2. **Keywords:** for example `food`. Each keyword is its own search. Leave it
   blank to get everything in the date range.
3. Tick **Posts**, **Comments**, or both.
4. **Start date** (and optional **End date**) as `YYYY-MM-DD`, e.g. `2026-10-01`.
5. **Max records** per search, up to 500.
6. Click **Pull Reddit data**. The bar shows progress.
7. When it finishes, a **Save** window opens. Choose where to put the CSV
   (it suggests your Documents folder). You can save it again later with
   **Save CSV…**.

**Made a typo?** Click **Cancel** while the pull is running. It stops right
away and nothing is saved, but everything you typed stays, so fix the mistake
and click **Pull Reddit data** again.

**Want a fresh screen?** Click **Clear** (when no pull is running). It puts
every field back to its default and clears the results. It asks first if you
haven't saved them.

## Tips

- Start small (e.g. 50 records) to check your search before a big pull.
- Comment searches with a keyword are the slowest kind. Posts are much faster.
- If you see "stopped early" in Details, the Reddit archive was busy. Your
  results so far are kept. Try a shorter date range or a more specific keyword.
- The last day or two of Reddit may not be in the archive yet.
