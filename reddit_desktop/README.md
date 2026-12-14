# Reddit Data Pull — desktop app (for instructors)

A stand-alone version of the class app's **Reddit Data Pull** page that
students run on their own computers. It's packaged with PyInstaller, so the
download carries its own Python: students never install Python or see a
terminal. If it doesn't work for a student, they use the class app page instead.

Student instructions: [STUDENT_GUIDE.md](STUDENT_GUIDE.md)

## What's here

| File | What it is |
|---|---|
| `reddit_desktop_app.py` | The window (Tkinter): form, Pull/Cancel/Save, progress bar, details log. Also `--self-test` used by the build. |
| `desktop_helpers.py` | Form checks, file name, Cancel support (no GUI code; tested in `tests/test_reddit_desktop_helpers.py`). |
| `requirements-build.txt` | Only for building: `requests`, `pyinstaller`. |
| `../src/tools/reddit_pull.py` | **The shared pull engine**, the same one the class app's worker uses. Fixes there apply to both. |
| `../.github/workflows/build-reddit-desktop.yml` | Builds the Mac and Windows apps on GitHub. |

How it differs from the class app page: no login, no queue (each student's
computer has its own internet address), no group folder (students choose
where to save). Limits: 500 records per search, 10 searches per pull.

## Building the apps

**One-time setup:** move `reddit_desktop/build-reddit-desktop.yml` into
`.github/workflows/`. GitHub only runs workflow files from that folder.

```bash
mv reddit_desktop/build-reddit-desktop.yml .github/workflows/
```

You don't need a Mac and a PC. GitHub builds both.

**Test build:** on GitHub, open the repo → **Actions** → **Build Reddit
desktop app** → **Run workflow**. In about 5–10 minutes the run page lists
three downloads under **Artifacts**: Mac Apple Silicon (zip), Mac Intel (zip),
and Windows (exe). (GitHub wraps each in an extra .zip; unzip that once.)

**Release for students:** create and push a tag:

```bash
git tag reddit-desktop-v1.0
git push origin reddit-desktop-v1.0
```

The same files are then attached to a GitHub **Release** named after the tag.
If the repo is **public**, give students the Release page link. If it's
**private**, students can't open GitHub links, so download the three files
yourself and post them on Canvas.

Each build runs the packaged app's self-test before uploading: window toolkit,
HTTPS certificates, pull engine, and one live Arctic Shift request. The log for
"Build (Mac)" / "Build (Windows)" ends with lines like `tk: ok`,
`live request: ok (10 posts)`, `RESULT: PASS`.

The Intel Mac build is optional. If GitHub can't run it, the other two still
finish. GitHub says Intel Mac build machines remain available until Fall 2027.

## Before giving it to students

Try each build once on a real computer. Unzip or open it, get past the
security warning (see the student guide), and do a 10-record pull:

- [ ] Mac (Apple chip)
- [ ] Windows
- [ ] Intel Mac, if anyone in the class has one

## Security warnings ("unidentified developer")

The apps aren't code-signed, so macOS and Windows warn on first open. The
student guide walks through allowing it. To remove the warnings entirely:

- **Mac:** an Apple Developer account ($99/year), then sign and notarize the
  `.app` in the workflow.
- **Windows:** a code-signing certificate, then sign the `.exe` in the workflow.

Occasionally antivirus software flags PyInstaller apps by mistake. The class
app page is the fallback.

## Running from source (for you, not students)

```bash
pip install requests
python reddit_desktop/reddit_desktop_app.py
```
