import csv
import io
import re
from datetime import datetime
from pathlib import Path

from config import REPORTS
from services.analytics_service import AnalyticsService
from services.appointment_service import AppointmentService
from services.billing_service import BillingService
from services.vaccination_service import VaccinationService
from services.vet_service import VetService
from services.visit_service import VisitService
from storage import SCHEMA, atomic_write
from utils import table
from validators import day


TITLES = (
    "Complete clinic summary", "Pet visit history", "Pet vaccination history",
    "Veterinarian schedule", "Daily appointments", "Service revenue",
    "Upcoming follow-ups", "Upcoming vaccinations", "Outstanding payments",
    "Appointment summary",
)


class ReportService:
    def __init__(self, storage, directory=REPORTS):
        self.storage = storage
        self.directory = Path(directory)

    @staticmethod
    def records(name, records):
        from dataclasses import fields
        headers = tuple(field.name for field in fields(SCHEMA[name][0]))
        return headers, [tuple(item.to_dict().values()) for item in records]

    def build(self, number, key="", start="", end=""):
        storage = self.storage
        title = TITLES[number - 1]
        if number in (1, 6):
            data = AnalyticsService(storage).calculate(start, end)
            if number == 1:
                headers, rows = ("Section", "Metric", "Value"), list(AnalyticsService.summary_rows(data))
            else:
                headers = ("Service", "Billed INR", "Collected INR", "Average INR")
                rows = [(label, f"{billed:.2f}", f"{collected:.2f}", f"{average:.2f}")
                        for label, billed, collected, average in data["services"]]
        elif number in (2, 7):
            service = VisitService(storage)
            headers, rows = self.records("visits", service.history(key) if number == 2 else service.upcoming())
        elif number in (3, 8):
            service = VaccinationService(storage)
            headers, rows = self.records("vaccinations", service.history(key) if number == 3 else service.reminders())
        elif number == 4:
            headers, rows = self.records("appointments", VetService(storage).schedule(key))
        elif number == 5:
            headers, rows = self.records("appointments", AppointmentService(storage).find(date=day(key).isoformat()))
        elif number == 9:
            billing = BillingService(storage)
            headers = ("Bill", "Appointment", "Service", "Billed INR", "Outstanding INR", "Status")
            rows = [(item.id, item.appointment_id, item.category, item.total, billing.balance(item), item.status)
                    for item in billing.find() if billing.balance(item) > 0]
        else:
            data = AnalyticsService(storage).calculate(start, end)
            headers = ("Metric", "Value")
            rows = [("Total", data["appointments"]), *data["statuses"].items(),
                    ("Completion percentage", f"{data['completion']:.2f}%"),
                    ("Cancellation percentage", f"{data['cancellation']:.2f}%")]
        scope = key or (f"{start or 'earliest'} to {end or 'latest'}" if start or end else "")
        return f"{title} ({scope})" if scope else title, headers, rows

    @staticmethod
    def display(title, headers, rows):
        return f"{title.upper()}\nGenerated {datetime.now():%Y-%m-%d %H:%M:%S}\n\n{table(headers, rows)}"

    def export(self, title, headers, rows, extension):
        if extension == "txt":
            return self.write_text(title, self.display(title, headers, rows))
        if extension != "csv":
            raise ValueError("Export format must be TXT or CSV.")
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(("Generated at", "Report", *headers))

        def spreadsheet_text(value):
            # Leave formulas entered in staff text inert in spreadsheet applications.
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                return "'" + value
            return value

        generated = datetime.now().isoformat(timespec="seconds")
        writer.writerows((generated, title, *map(spreadsheet_text, row)) for row in rows)
        if not rows:
            writer.writerow((generated, title))
        return self._write(title, "csv", stream.getvalue())

    def write_text(self, title, text):
        return self._write(title, "txt", text + "\n")

    def _write(self, title, extension, content):
        self.directory.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = self.directory / f"{slug}_{stamp}.{extension}"
        atomic_write(path, content)
        return path
