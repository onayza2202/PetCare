import csv
import io
from contextlib import redirect_stdout
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from main import ClinicCLI
from seed_data import load_demo
from services.report_service import ReportService, TITLES
from storage import Storage


class WorkflowTests(TestCase):
    def test_scripted_menu_from_registration_to_revenue(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            cli = ClinicCLI(Storage(data), root / "reports")
            today = date.today()
            # Keep this deterministic even if the test is run after the sample time.
            cli.appointments.now = lambda: datetime.combine(today, datetime.min.time())
            answers = [
                "01", "01", "Riya", "9876543210", "riya@example.invalid", "Demo Lane", "00",
                "02", "01", "OWN001", "Milo", "Dog", "Indie", "2020-01-01", "Male", "Tag 1", "00",
                "03", "01", "Dr. Sen", "General", "9876543210", today.strftime("%A"), "09:00", "17:00", "00",
                "04", "01", "PET001", "VET001", today.isoformat(), "10:00", "General Consultation", "", "00",
                "05", "01", "APT001", "", "Staff note", "General Consultation", "", "00",
                "07", "01", "APT001", "50", "20", "03", "BIL001", "100", "Cash", "",
                "06", "BIL001", "00",
                "09", "01", "00",
                "10", "09", "csv", "00", "00",
            ]
            output = io.StringIO()
            with patch("builtins.input", side_effect=answers) as prompt, redirect_stdout(output):
                cli.run()
            self.assertEqual(prompt.call_count, len(answers))
            self.assertNotIn("Error:", output.getvalue())
            self.assertIn("PETCARE CLINIC ANALYTICS", output.getvalue())
            self.assertIn("430.00", output.getvalue())
            reopened = Storage(data)
            self.assertEqual(reopened.all("appointments")[0].status, "Completed")
            self.assertEqual(reopened.all("bills")[0].status, "Partially Paid")
            self.assertEqual(len(reopened.all("payments")), 1)
            self.assertEqual(len(list((root / "reports").glob("invoice_bil001_*.txt"))), 1)
            with next((root / "reports").glob("outstanding_payments_*.csv")).open(
                encoding="utf-8", newline=""
            ) as stream:
                rows = list(csv.reader(stream))
            self.assertEqual(rows[0][-1], "Status")
            self.assertEqual(rows[1][-2:], ["430.00", "Partially Paid"])

    def test_demo_and_all_ten_report_exports(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            db = Storage(root / "data")
            load_demo(db)
            counts = [len(db.all(name)) for name in ("owners", "pets", "veterinarians", "appointments")]
            self.assertEqual(counts, [10, 15, 5, 40])
            self.assertEqual({item.status for item in db.all("bills")},
                             {"Paid", "Unpaid", "Partially Paid"})
            completed = {item.id for item in db.all("appointments") if item.status == "Completed"}
            self.assertEqual(completed, {item.appointment_id for item in db.all("visits")})
            service = ReportService(db, root / "reports")
            keys = {2: "PET001", 3: "PET001", 4: "VET001", 5: date.today().isoformat()}
            for index in range(1, len(TITLES) + 1):
                with self.subTest(report=index):
                    report = service.build(index, keys.get(index, ""))
                    for extension in ("txt", "csv"):
                        path = service.export(*report, extension)
                        self.assertGreater(path.stat().st_size, 0)
            self.assertEqual(len(list((root / "reports").iterdir())), 20)
