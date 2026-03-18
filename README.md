# NJ MVC REAL ID watcher

This is a small Python watcher for **NJ MVC REAL ID** appointments. It polls the NJ MVC TeleGov scheduling pages, filters slots to the date windows you care about, and alerts you when new matching openings appear.

It is preconfigured for these locations:

- Bayonne
- Elizabeth
- Edison
- Randolph
- South Plainfield

You can change both the **locations** and the **date ranges** from the command line.

## What it does

- checks NJ MVC REAL ID appointment pages repeatedly
- filters openings to only the date ranges you specify
- avoids duplicate alerts by remembering which slots it already told you about
- supports notifications by:
  - console output
  - email (SMTP)
  - SMS (Twilio)
  - desktop notification (plyer)
  - generic webhook

## Quick start

### 1) Create a virtual environment

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2) Install dependencies

```bash
pip install -r requirements.txt
```

### 3) Optional: set up notifications

Copy `.env.example` to `.env` and fill in the values you want.

**macOS / Linux**

```bash
cp .env.example .env
```

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

You only need the credentials for the notification methods you actually use.

## Example commands

### Your requested date windows

```bash
python nj_mvc_real_id_watcher.py \
  --locations bayonne elizabeth edison randolph "south plainfield" \
  --date-range 2026-03-16:2026-03-20 \
  --date-range 2026-03-23:2026-03-27 \
  --interval 300 \
  --notify-console \
  --notify-email
```

### One-shot test run

```bash
python nj_mvc_real_id_watcher.py \
  --locations bayonne elizabeth edison randolph "south plainfield" \
  --date-range 2026-03-16:2026-03-20 \
  --date-range 2026-03-23:2026-03-27 \
  --once \
  --notify-console
```

### SMS instead of email

```bash
python nj_mvc_real_id_watcher.py \
  --locations bayonne elizabeth edison randolph "south plainfield" \
  --date-range 2026-03-16:2026-03-20 \
  --date-range 2026-03-23:2026-03-27 \
  --interval 300 \
  --notify-sms
```

### Different custom date range

```bash
python nj_mvc_real_id_watcher.py \
  --locations bayonne edison \
  --date-range 2026-04-01:2026-04-10 \
  --interval 180 \
  --notify-console
```

## Notes on notifications

### Email

For Gmail, use an **app password**, not your normal account password.

### SMS

The script uses **Twilio** for text messages. That is the cleanest reliable option for most users.

### Desktop notifications

Desktop notifications are handy while you are logged into your own machine, but they obviously will not fire if your computer is asleep or the script is not running.

## Running it continuously

### Cron on macOS / Linux

Open your crontab:

```bash
crontab -e
```

Example entry that runs every 5 minutes:

```cron
*/5 * * * * cd /path/to/nj_mvc_real_id_watcher && /path/to/python nj_mvc_real_id_watcher.py --locations bayonne elizabeth edison randolph "south plainfield" --date-range 2026-03-16:2026-03-20 --date-range 2026-03-23:2026-03-27 --once --notify-email >> watcher.log 2>&1
```

### Windows Task Scheduler

Create a basic task that runs every 5 minutes and points to:

```powershell
py C:\path\to\nj_mvc_real_id_watcher.py --locations bayonne elizabeth edison randolph "south plainfield" --date-range 2026-03-16:2026-03-20 --date-range 2026-03-23:2026-03-27 --once --notify-email
```

## Caveats

- This is a **best-effort scraper** for a public government scheduling site. If NJ MVC changes the page structure or adds anti-bot controls, the script may need an update.
- Polling too aggressively is not a good idea. A 3- to 5-minute interval is a more reasonable starting point.
- Appointment openings can disappear quickly.

## Files

- `nj_mvc_real_id_watcher.py` - the watcher
- `requirements.txt` - dependencies
- `.env.example` - sample notification settings
