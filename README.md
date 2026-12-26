# personal-garmin-mcp

A small, read-only [MCP](https://modelcontextprotocol.io) server that lets Claude Desktop
answer questions about your own Garmin data: sleep, recovery, fitness, training and trends. It can also read the workouts you log in
[Everfit](#everfit-optional) and use them for your strength exercises, reps and weights.

> **Unofficial and for personal use.** This project is not affiliated with, endorsed by or
> supported by Garmin. It uses Garmin's official
> [Personal API client](https://github.com/garmin/connect-personal-api-python).
> Garmin's terms allow the Personal API for your own data and non-commercial use only.
> Nothing here is medical advice.

## Tools

| Tool | What it returns |
|---|---|
| `get_sleep` | Sleep score, hours, need and stages |
| `get_recovery` | HRV and baseline, resting heart rate, stress, Body Battery |
| `get_fitness` | VO2 max and fitness age |
| `list_activities` | Recent activities with strength totals |
| `get_activity_details` | One activity, with every strength set (reps, weight, rest) |
| `get_everfit_workouts` | Workouts logged in Everfit, set by set (needs Everfit) |
| `get_trends` | Last 7 days against the previous 4 weeks, with missing data flagged |

It works with any Garmin tracker that syncs to Garmin Connect. A metric your device does not
record is reported as not available.

## Setup

You need Python 3.12 or newer, Git, Claude Desktop and a Garmin Connect account.

### 1. Install

macOS:

```bash
git clone https://github.com/YellYen/personal-garmin-mcp.git
cd personal-garmin-mcp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p .secrets && chmod 700 .secrets
```

Windows (PowerShell):

```powershell
git clone https://github.com/YellYen/personal-garmin-mcp.git
cd personal-garmin-mcp
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
mkdir .secrets
```

### 2. Create your own API key

1. Sign in to Garmin Connect and open
   <https://connect.garmin.com/app/settings/personalApiToken>.
2. Select **Create Key**, accept the terms and choose an expiry date.
3. Select **Create** and copy the key. Garmin shows it only once.

Save it to `.secrets/api-key` straight from the clipboard, so it stays out of your shell history.

macOS:

```bash
pbpaste > .secrets/api-key && chmod 600 .secrets/api-key
```

Windows (PowerShell):

```powershell
Get-Clipboard | Set-Content -NoNewline .secrets\api-key
```

Keys expire. When yours does, create a new one and replace the file. Never share it or commit it.

### 3. Check the connection

This prints field names only, not your values.

```bash
.venv/bin/python scripts/check_shapes.py
```

On Windows use `.venv\Scripts\python scripts\check_shapes.py`.

### 4. Add it to Claude Desktop

In Claude Desktop open **Settings > Developer > Edit Config**. Back up the file, then add the
`garmin` entry, keeping any servers already there. Use full paths.

macOS:

```json
{
  "mcpServers": {
    "garmin": {
      "command": "/full/path/to/personal-garmin-mcp/.venv/bin/python",
      "args": ["/full/path/to/personal-garmin-mcp/server.py"]
    }
  }
}
```

Windows (double each backslash):

```json
{
  "mcpServers": {
    "garmin": {
      "command": "C:\\path\\to\\personal-garmin-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\personal-garmin-mcp\\server.py"]
    }
  }
}
```

Quit Claude Desktop completely and open it again. macOS may ask whether Claude can access the
folder that holds the project.

## Everfit (optional)

If you log your lifting in Everfit, it becomes the source for exercises, reps and weights.
Garmin stays the source for time, heart rate, load and recovery.

> **Read before using.** Everfit has no official API for your own workout log. This uses the
> private endpoints of its mobile app and identifies itself as the iOS app, based on
> [everfit-internal-api](https://github.com/tiararodney/everfit-internal-api). It may stop
> working at any time and may be against Everfit's terms, which could affect your account.

You need an Everfit email and password (not Google or Apple sign-in). In your own terminal:

```bash
.venv/bin/python scripts/everfit_login.py
```

On Windows use `.venv\Scripts\python scripts\everfit_login.py`. Enter the emailed code if asked.
Your password goes into the system keychain and the sign-in token into `.secrets/`. The server
renews the token by itself; if Everfit asks for a new code, run the script again. Then restart
Claude Desktop.

How sessions are matched:

- A Garmin strength activity gets the Everfit workout done on the same date. With several on one
  date, the one overlapping in time is used; if that is not clear, none is chosen.
- Only sets ticked as done in Everfit count. Pounds are converted to kilograms.
- Rest times and RPE are not reported, as they may be the prescribed values.
- Without a match, or if Everfit cannot be reached, Garmin's data is used and marked
  `source: garmin` with the reason.

To disconnect, delete `.secrets/everfit-session.json` and `data/everfit/`, and remove the
`personal-garmin-mcp:everfit` entry from your keychain.

## Web dashboard

You can also browse the same data yourself, without an AI assistant:

```bash
.venv/bin/python web.py
```

On Windows use `.venv\Scripts\python web.py`. Then open <http://127.0.0.1:8765>. It has five
views: an overview of the last 7 days against the previous 4 weeks, recovery, training load
beside the following night's sleep, strength, and activities. Use `--port` if 8765 is taken.

It listens on your computer only, loads nothing from the internet and is read-only. It has no
password, so other people who use this computer can open it while it is running.

## Try asking

- "How does this week's sleep compare with the past month?"
- "Why might my HRV be lower this week? Show the numbers."
- "How has my squat changed over the last five weeks?"

## What data reaches the AI assistant

When the assistant calls a tool, the answer is sent to the AI service you use and handled
under that service's privacy terms. Depending on the tool this includes:

- dates and times, sleep scores, stages and sleep need
- HRV, resting heart rate, stress and Body Battery
- VO2 max, fitness age, your actual age, and the factors behind fitness age (which can include
  BMI or body fat)
- activity ID, type, duration, distance, heart rate, calories, training load and effect
- strength exercises, sets, reps, weights and rest times
- from Everfit: workout titles, dates, times, exercises, reps and weights

Notes and messages in Everfit are not sent. The tools do **not** send your name, email, Garmin profile or device IDs, GPS positions,
locations or activity names. Your API key and token are never part of an answer.

## What is stored on your computer

- `.secrets/`: your Garmin API key and token, and your Everfit email and token
- `data/`: cached Garmin responses and downloaded activity files. These are Garmin's raw files
  and **can contain GPS positions and profile IDs**. You can delete the folder at any time.

Everfit responses are cached in `data/everfit/` as received, including notes and profile IDs.

Both folders are ignored by Git. An activity file is downloaded once; delete it from
`data/activities/` to fetch it again.

## Limits

- Read-only: nothing is written to your Garmin or Everfit account.
- Per-set reps and weights come from the original activity file. Edits made later in Garmin
  Connect may show only in the per-exercise totals; the tool flags a difference.
- Garmin rate-limits the Personal API.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pre-commit install
.venv/bin/python -m pytest
```

Tests use made-up data only. The pre-commit hooks block private files, your own key and token,
and other likely secrets.

## License

[MIT](LICENSE). The dependencies keep their own licenses; `garmin-fit-sdk` is under Garmin's
FIT Protocol License.
