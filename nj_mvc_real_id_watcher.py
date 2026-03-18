#!/usr/bin/env python3
import argparse
import os
import re
import smtplib
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Dict, List, Optional, Set, Tuple
import random

import requests
from bs4 import BeautifulSoup

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

try:
    from twilio.rest import Client as TwilioClient
except ImportError:
    TwilioClient = None


BASE_URL = "https://telegov.njportal.com/njmvc/AppointmentWizard/12/{location_id}?date={date}"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# IMPORTANT:
# These ids should be verified by you in the browser because TeleGov location ids can change
# or may not match guesses from older scripts.
LOCATION_IDS: Dict[str, int] = {
    "bayonne": 125,
    "elizabeth": 265,
    "edison": 132,
    "randolph": 145,
    "south plainfield": 131, 
}

DATE_LINE_RE = re.compile(
    r"Time of Appointment for\s+([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\s*:",
    re.IGNORECASE,
)

TIME_RE = re.compile(r"\b(\d{1,2}:\d{2}\s?[AP]M\s?EDT)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Opening:
    location: str
    location_id: int
    requested_date: str
    displayed_date: str
    url: str
    times: Tuple[str, ...]


def load_environment() -> None:
    if load_dotenv is not None:
        load_dotenv()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Watch NJ MVC REAL ID openings for exact target dates."
    )
    parser.add_argument(
        "--locations",
        nargs="+",
        required=True,
        help='Locations to check, e.g. bayonne elizabeth edison randolph "south plainfield"',
    )
    parser.add_argument(
        "--date-range",
        action="append",
        required=True,
        help="Date range in YYYY-MM-DD:YYYY-MM-DD format. Can be repeated.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Polling interval in seconds. Default: 300",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="HTTP timeout in seconds. Default: 20",
    )
    parser.add_argument(
        "--notify-console",
        action="store_true",
        help="Print alerts to console.",
    )
    parser.add_argument(
        "--notify-email",
        action="store_true",
        help="Send alerts by email using SMTP settings in .env",
    )
    parser.add_argument(
        "--notify-twilio",
        action="store_true",
        help="Send alerts by SMS using Twilio settings in .env",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one scan and exit.",
    )
    return parser.parse_args()


def normalize_location(location: str) -> str:
    normalized = " ".join(location.strip().lower().split())
    if normalized not in LOCATION_IDS:
        valid = ", ".join(sorted(LOCATION_IDS.keys()))
        raise ValueError(f"Unknown location '{location}'. Valid values: {valid}")
    return normalized


def build_url(location: str, date_str: str) -> str:
    return BASE_URL.format(location_id=LOCATION_IDS[location], date=date_str)


def generate_dates_from_range(range_str: str) -> List[str]:
    try:
        start_str, end_str = range_str.split(":", 1)
        start = datetime.strptime(start_str, "%Y-%m-%d").date()
        end = datetime.strptime(end_str, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(
            f"Bad --date-range '{range_str}'. Use YYYY-MM-DD:YYYY-MM-DD"
        ) from exc

    if end < start:
        raise ValueError(f"End date is before start date in range '{range_str}'")

    out: List[str] = []
    current = start
    while current <= end:
        out.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    return out


def generate_dates(date_ranges: List[str]) -> List[str]:
    all_dates: Set[str] = set()
    for item in date_ranges:
        all_dates.update(generate_dates_from_range(item))
    return sorted(all_dates)


def parse_displayed_date(html: str) -> Optional[str]:
    text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    match = DATE_LINE_RE.search(text)
    if not match:
        return None

    raw = match.group(1)
    try:
        dt = datetime.strptime(raw, "%B %d, %Y")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        try:
            dt = datetime.strptime(raw, "%b %d, %Y")
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return None


def extract_times(html: str) -> Tuple[str, ...]:
    text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    matches = TIME_RE.findall(text)
    seen: List[str] = []
    for match in matches:
        cleaned = " ".join(match.upper().split())
        if cleaned not in seen:
            seen.append(cleaned)
    return tuple(seen)


def check_date(
    session: requests.Session,
    location: str,
    date_str: str,
    timeout: int,
) -> Optional[Opening]:
    url = build_url(location, date_str)
    response = session.get(url, headers=HEADERS, timeout=timeout)
    response.raise_for_status()

    html = response.text
    displayed_date = parse_displayed_date(html)

    # Exact-date check: only alert if TeleGov is actually showing the date we asked for.
    if displayed_date != date_str:
        return None

    times = extract_times(html)
    if not times:
        return None

    return Opening(
        location=location,
        location_id=LOCATION_IDS[location],
        requested_date=date_str,
        displayed_date=displayed_date,
        url=url,
        times=times,
    )


def format_alert(opening: Opening) -> str:
    return (
        f"NJ MVC REAL ID opening detected\n"
        f"Location: {opening.location.title()}\n"
        f"Location ID: {opening.location_id}\n"
        f"Requested Date: {opening.requested_date}\n"
        f"Displayed Date: {opening.displayed_date}\n"
        f"Times: {', '.join(opening.times)}\n"
        f"URL: {opening.url}"
    )


def send_email_alert(subject: str, body: str) -> None:
    smtp_server = os.getenv("EMAIL_SMTP_SERVER")
    smtp_port = int(os.getenv("EMAIL_SMTP_PORT", "587"))
    username = os.getenv("EMAIL_USERNAME")
    password = os.getenv("EMAIL_PASSWORD")
    to_addr = os.getenv("EMAIL_TO")
    from_addr = os.getenv("EMAIL_FROM", username)

    missing = [
        name
        for name, value in [
            ("EMAIL_SMTP_SERVER", smtp_server),
            ("EMAIL_USERNAME", username),
            ("EMAIL_PASSWORD", password),
            ("EMAIL_TO", to_addr),
        ]
        if not value
    ]
    if missing:
        raise RuntimeError(f"Missing email env vars: {', '.join(missing)}")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(body)

    with smtplib.SMTP(smtp_server, smtp_port, timeout=30) as server:
        server.starttls()
        server.login(username, password)
        server.send_message(msg)


def send_twilio_alert(body: str) -> None:
    if TwilioClient is None:
        raise RuntimeError("twilio package is not installed. Run: pip install twilio")

    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_FROM_NUMBER")
    to_number = os.getenv("TWILIO_TO_NUMBER")

    missing = [
        name
        for name, value in [
            ("TWILIO_ACCOUNT_SID", account_sid),
            ("TWILIO_AUTH_TOKEN", auth_token),
            ("TWILIO_FROM_NUMBER", from_number),
            ("TWILIO_TO_NUMBER", to_number),
        ]
        if not value
    ]
    if missing:
        raise RuntimeError(f"Missing Twilio env vars: {', '.join(missing)}")

    client = TwilioClient(account_sid, auth_token)
    client.messages.create(body=body, from_=from_number, to=to_number)


def notify(opening: Opening, do_console: bool, do_email: bool, do_twilio: bool) -> None:
    subject = f"NJ MVC REAL ID opening: {opening.location.title()} {opening.displayed_date}"
    body = format_alert(opening)

    if do_console:
        print("\n" + "=" * 80)
        print(body)
        print("=" * 80 + "\n")

    if do_email:
        send_email_alert(subject, body)

    if do_twilio:
        send_twilio_alert(body)


def main() -> int:
    args = parse_args()
    load_environment()

    try:
        locations = [normalize_location(loc) for loc in args.locations]
        dates = generate_dates(args.date_range)
    except ValueError as exc:
        print(f"Argument error: {exc}", file=sys.stderr)
        return 2

    if not (args.notify_console or args.notify_email or args.notify_twilio):
        print(
            "No notification method selected. Use at least one of: "
            "--notify-console, --notify-email, --notify-twilio",
            file=sys.stderr,
        )
        return 2

    print("Watching NJ MVC REAL ID appointments")
    print(f"Locations: {', '.join(loc.title() for loc in locations)}")
    print(f"Dates: {dates[0]} to {dates[-1]} ({len(dates)} total dates)")
    print(f"Interval: {args.interval} seconds")
    print("Press Ctrl+C to stop.\n")

    seen_openings: Set[Tuple[str, str, Tuple[str, ...]]] = set()
    session = requests.Session()

    try:
        while True:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"[{now}] Starting scan...")

            for location in locations:
                for date_str in dates:
                    try:
                        opening = check_date(session, location, date_str, args.timeout)
                        if opening is None:
                            # print(f"  - {location.title():16} {date_str}: no exact-date opening")
                            continue

                        print(f"  ! {location.title():16} {date_str}: exact-date opening found")
                        key = (opening.location, opening.displayed_date, opening.times)
                        if key not in seen_openings:
                            notify(
                                opening,
                                do_console=args.notify_console,
                                do_email=args.notify_email,
                                do_twilio=args.notify_twilio,
                            )
                            seen_openings.add(key)
                    except requests.HTTPError as exc:
                        print(f"  x {location.title():16} {date_str}: HTTP error: {exc}")
                    except requests.RequestException as exc:
                        print(f"  x {location.title():16} {date_str}: request error: {exc}")
                    except Exception as exc:
                        print(f"  x {location.title():16} {date_str}: unexpected error: {exc}")
                    finally:
                        time.sleep(random.uniform(0.5, 1.0))
            if args.once:
                break

            print(f"Scan complete. Sleeping {args.interval} seconds.\n")
            time.sleep(args.interval)

    except KeyboardInterrupt:
        print("\nStopped by user.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())