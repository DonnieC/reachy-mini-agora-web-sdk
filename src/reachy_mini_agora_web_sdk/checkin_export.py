"""Excel export for local check-in records."""

from __future__ import annotations

from io import BytesIO
from collections.abc import Sequence

from openpyxl import Workbook
from openpyxl.styles import Font

from reachy_mini_agora_web_sdk.checkin_store import StoredCheckin


HEADERS = (
    "Check-in ID",
    "Guest name",
    "Guest email",
    "Event ID",
    "Check-in time",
    "Ticket fingerprint",
)


def build_checkins_workbook(records: Sequence[StoredCheckin]) -> bytes:
    """Build an in-memory `.xlsx` workbook from public check-in fields."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Check-ins"
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:F1"

    for record in records:
        sheet.append(
            (
                record.id,
                record.guest_name,
                record.guest_email,
                record.event_id,
                record.checked_in_at,
                record.ticket_fingerprint,
            )
        )

    for column, width in zip("ABCDEF", (14, 28, 32, 22, 26, 68), strict=True):
        sheet.column_dimensions[column].width = width

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
