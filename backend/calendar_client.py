"""
Google Calendar integration: create events using a service account.
Requires GOOGLE_APPLICATION_CREDENTIALS (path to service account JSON) and
GOOGLE_CALENDAR_ID (calendar ID; the calendar must be shared with the service account email).
"""

import os
from datetime import datetime, timedelta
from typing import Optional

# Default timezone for event start/end when not specified
DEFAULT_TIMEZONE = "UTC"


def _get_calendar_service():
    """Build Calendar API service from service account credentials."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if not creds_path or not os.path.isfile(creds_path):
        return None, "GOOGLE_APPLICATION_CREDENTIALS not set or file not found."

    scopes = ["https://www.googleapis.com/auth/calendar.events"]
    creds = service_account.Credentials.from_service_account_file(creds_path, scopes=scopes)
    service = build("calendar", "v3", credentials=creds)
    return service, None


def create_event(
    title: str,
    start_iso: Optional[str] = None,
    end_iso: Optional[str] = None,
    timezone: str = DEFAULT_TIMEZONE,
    description: Optional[str] = None,
) -> str:
    """
    Create a single event on the user's Google Calendar (the one identified by GOOGLE_CALENDAR_ID).
    Returns a success message with the event link, or an error string.
    """
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID")
    if not calendar_id:
        return "GOOGLE_CALENDAR_ID is not set. Set it to your calendar ID (and share that calendar with the service account email)."

    service, err = _get_calendar_service()
    if err:
        return err

    now = datetime.utcnow()
    if start_iso:
        try:
            start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        except ValueError:
            return f"Invalid start_iso: {start_iso}. Use ISO 8601, e.g. 2025-03-05T15:00:00"
    else:
        start_dt = now.replace(hour=9, minute=0, second=0, microsecond=0)
        if start_dt < now:
            start_dt += timedelta(days=1)

    if end_iso:
        try:
            end_dt = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
        except ValueError:
            return f"Invalid end_iso: {end_iso}. Use ISO 8601."
    else:
        end_dt = start_dt + timedelta(hours=1)

    # Calendar API expects RFC3339 with timezone
    start_rfc = start_dt.strftime("%Y-%m-%dT%H:%M:%S")
    end_rfc = end_dt.strftime("%Y-%m-%dT%H:%M:%S")

    body = {
        "summary": title,
        "start": {"dateTime": start_rfc, "timeZone": timezone},
        "end": {"dateTime": end_rfc, "timeZone": timezone},
    }
    if description:
        body["description"] = description

    try:
        event = service.events().insert(calendarId=calendar_id, body=body).execute()
        link = event.get("htmlLink", "")
        return f"Added to Google Calendar: \"{title}\". {link}" if link else f"Added to Google Calendar: \"{title}\"."
    except Exception as e:
        return f"Failed to create calendar event: {e}"
