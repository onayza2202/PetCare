from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
DURATION = 30
REMINDER_DAYS = 7
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
STATUSES = ("Scheduled", "Completed", "Cancelled", "Missed")
METHODS = ("Cash", "UPI", "Card", "Bank Transfer")
DEFAULT_SERVICES = {
    "General Consultation": "500.00", "Grooming": "800.00",
    "Vaccination Record": "600.00", "Follow-up": "300.00",
}
