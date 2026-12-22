from datetime import date, datetime, timedelta
from tempfile import TemporaryDirectory
from unittest import TestCase
from utils import DAYS
from appointments import AppointmentService
from management import OwnerService
from management import PetService
from management import VetService
from storage import Storage
from decimal import Decimal
from analytics import AnalyticsService
from billing import BillingService
from appointments import VisitService
from unittest.mock import patch
from storage import Storage, StorageError, atomic_write
from datetime import timedelta
from appointments import VaccinationService
import csv
import io
from contextlib import redirect_stdout
from datetime import date, datetime
from pathlib import Path
from main import ClinicCLI, load_demo
from reports import ReportService, TITLES


class ClinicCase(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Storage(folder.name)
        self.today = date.today()
        self.tomorrow = (self.today + timedelta(days=1)).isoformat()
        self.owners = OwnerService(self.db)
        self.pets = PetService(self.db)
        self.vets = VetService(self.db)
        self.appointments = AppointmentService(self.db, lambda: datetime.combine(self.today, datetime.min.time()))
        self.owner = self.owners.save("Demo Owner", "9876543210", "demo@example.invalid", "Demo lane")
        self.pet = self.add_pet()
        self.vet = self.add_vet()

    def add_pet(self):
        return self.pets.save(self.owner.id, "Pip", "Cat", "Indie", "2020-01-01", "Female")

    def add_vet(self):
        return self.vets.save("Dr. Demo", "General", "9876543210", ", ".join(DAYS), "09:00", "17:00")

    def book(self, time="10:00", pet=None, vet=None, date=None, key=None):
        return self.appointments.book((pet or self.pet).id, (vet or self.vet).id,
                                      date or self.tomorrow, time, "General Consultation", key)

    def complete(self):
        from appointments import VisitService
        item = self.book(date=self.today.isoformat())
        VisitService(self.db).save(item.id, self.today.isoformat(), "Staff note", "General Consultation")
        return item


class AnalyticsTests(ClinicCase):
    def test_revenue_and_percentages(self):
        completed = self.complete()
        other = self.book()
        self.appointments.status(other.id, "Cancelled")
        self.book("11:00")
        billing = BillingService(self.db)
        bill = billing.bill(completed.id)
        billing.pay(bill.id, "125", "Cash")
        data = AnalyticsService(self.db).calculate()
        self.assertEqual((data["billed"], data["collected"], data["outstanding"]),
                         (Decimal("500.00"), Decimal("125.00"), Decimal("375.00")))
        self.assertAlmostEqual(data["completion"], 100 / 3)
        self.assertAlmostEqual(data["cancellation"], 100 / 3)
        self.assertEqual(list(data["workload"].values()), [2])
        self.assertEqual(AnalyticsService(self.db).calculate(self.tomorrow)["appointments"], 2)

    def test_tied_rankings_include_both_vets(self):
        self.add_vet()
        data = AnalyticsService(self.db).calculate()
        self.assertEqual(len(data["highest"]), 2)
        self.assertEqual(data["highest"], data["lowest"])


class EmptyAnalyticsTests(TestCase):
    def test_empty_dashboard(self):
        with TemporaryDirectory() as directory:
            service = AnalyticsService(Storage(directory))
            data = service.calculate()
            self.assertEqual(data["completion"], 0)
            self.assertEqual(data["highest"], [])
            self.assertEqual(data["collected"], Decimal("0.00"))
            self.assertIn("PETCARE CLINIC ANALYTICS", service.dashboard(data))


class AppointmentTests(ClinicCase):
    def test_booking_and_filter(self):
        booked = self.book()
        self.assertEqual(booked.status, "Scheduled")
        self.assertEqual(self.appointments.find(vet_id=self.vet.id.lower()), [booked])

    def test_vet_hours_and_availability_change(self):
        with self.assertRaisesRegex(ValueError, "working"):
            self.book("16:45")
        booked = self.book()
        with self.assertRaisesRegex(ValueError, booked.id):
            self.vets.save(self.vet.name, "General", self.vet.contact, self.vet.days, "11:00", "17:00", self.vet.id)
        self.assertNotIn(("10:00", "10:30"), self.appointments.slots(self.vet.id, self.tomorrow))

    def test_reject_nonworking_weekday(self):
        from utils import DAYS
        from datetime import date
        index = date.fromisoformat(self.tomorrow).weekday()
        vet = self.vets.save("Dr. Demo", "General", "9876543210", DAYS[(index + 1) % 7], "09:00", "17:00")
        with self.assertRaisesRegex(ValueError, "working"):
            self.book(vet=vet)

    def test_overlap_same_vet(self):
        self.book()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.book("10:15", pet=self.add_pet())

    def test_overlap_same_pet_different_vet(self):
        self.book()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.book("10:15", vet=self.add_vet())

    def test_adjacent_booking(self):
        self.book()
        self.assertEqual(self.book("10:30").time, "10:30")

    def test_reschedule_excludes_self_but_checks_others(self):
        item = self.book()
        other = self.book("11:00")
        self.assertEqual(self.book("10:15", key=item.id).id, item.id)
        with self.assertRaisesRegex(ValueError, other.id):
            self.book("10:45", key=item.id)

    def test_cancelled_slot_reuse(self):
        item = self.book()
        self.appointments.status(item.id, "Cancelled")
        self.assertNotEqual(self.book().id, item.id)

    def test_invalid_transition_and_duplicate_visit(self):
        item = self.complete()
        with self.assertRaises(ValueError):
            self.appointments.status(item.id, "Cancelled")
        with self.assertRaisesRegex(ValueError, "already has a visit"):
            VisitService(self.db).save(item.id, self.today.isoformat(), "Notes", "Service")

    def test_cancelled_or_missed_visit_rejected(self):
        from datetime import datetime
        self.appointments.now = lambda: datetime.combine(self.today, datetime.min.time())
        for final in ("Cancelled", "Missed"):
            item = self.book(date=self.today.isoformat())
            self.appointments.now = lambda: datetime.combine(self.today, datetime.max.time())
            self.appointments.status(item.id, final)
            with self.assertRaisesRegex(ValueError, "scheduled"):
                VisitService(self.db).save(item.id, self.today.isoformat(), "Notes", "Service")
            self.appointments.now = lambda: datetime.combine(self.today, datetime.min.time())


class BillingTests(ClinicCase):
    def setUp(self):
        super().setUp()
        self.billing = BillingService(self.db)
        self.item = self.complete()

    def test_bill_formula_price_snapshot_and_duplicate(self):
        bill = self.billing.bill(self.item.id, "23.455", "3.00")
        self.assertEqual(bill.total, Decimal("520.46"))
        self.billing.category("General Consultation", "600", "price")
        self.assertEqual(self.billing.find(bill.id)[0].base, Decimal("500.00"))
        with self.assertRaisesRegex(ValueError, "already has a bill"):
            self.billing.bill(self.item.id)

    def test_discount_and_fee_validation(self):
        for fees, discount in (("0", "501"), ("-1", "0"), ("0", "-1")):
            with self.subTest(fees=fees, discount=discount), self.assertRaises(ValueError):
                self.billing.bill(self.item.id, fees, discount)

    def test_partial_then_full_payment(self):
        bill = self.billing.bill(self.item.id)
        self.billing.pay(bill.id, "100", "UPI")
        self.assertEqual(self.billing.find(bill.id)[0].status, "Partially Paid")
        self.assertEqual(self.billing.balance(bill), Decimal("400.00"))
        self.billing.pay(bill.id, "400", "Card")
        self.assertEqual(self.billing.find(bill.id)[0].status, "Paid")

    def test_overpayment_rejected(self):
        bill = self.billing.bill(self.item.id)
        with self.assertRaises(ValueError):
            self.billing.pay(bill.id, "501", "Cash")
        self.assertEqual(self.billing.payments(bill.id), [])

    def test_deactivation_preserves_history_and_blocks_booking(self):
        self.billing.category("General Consultation", action="deactivate")
        with self.assertRaisesRegex(ValueError, "active"):
            self.book()
        self.assertEqual(self.billing.bill(self.item.id).base, Decimal("500.00"))


class StorageTests(ClinicCase):
    def test_persistence_and_id_counter(self):
        self.pets.delete(self.pet.id)
        restarted = Storage(self.db.directory)
        self.assertEqual(restarted.all("owners"), [self.owner])
        self.assertEqual(restarted.all("pets"), [])
        self.assertEqual(restarted.next_id("pets"), "PET002")

    def test_invalid_file_preserved(self):
        path = self.db.directory / "appointments.json"
        path.write_text("{bad json", encoding="utf-8")
        with self.assertRaises(StorageError):
            Storage(self.db.directory)
        self.assertEqual(path.read_text(encoding="utf-8"), "{bad json")

    def test_invalid_csv_preserved(self):
        path = self.db.directory / "pets.csv"
        path.write_text("incorrect,header\n", encoding="utf-8")
        with self.assertRaises(StorageError):
            Storage(self.db.directory)
        self.assertEqual(path.read_text(encoding="utf-8"), "incorrect,header\n")

    def test_recovers_interrupted_visit_transaction(self):
        item = self.book(date=self.today.isoformat())

        def fail_on_appointments(path, content):
            if path.name == "appointments.json":
                raise OSError("simulated write failure")
            atomic_write(path, content)

        with patch("storage.atomic_write", side_effect=fail_on_appointments), self.assertRaises(StorageError):
            VisitService(self.db).save(item.id, self.today.isoformat(), "Notes", "Service")
        restarted = Storage(self.db.directory)
        self.assertEqual(restarted.all("appointments")[0].status, "Completed")
        self.assertEqual(restarted.all("visits")[0].appointment_id, item.id)
        self.assertFalse((self.db.directory / ".transaction.json").exists())


class ValidationTests(ClinicCase):
    def test_owner_registration_and_search(self):
        self.assertEqual(self.owners.find("demo own"), [self.owner])
        with self.assertRaises(ValueError):
            self.owners.save("Owner", "12", "owner@example.invalid", "Demo lane")
        with self.assertRaises(ValueError):
            self.owners.save("Owner", "1234567890", "bad email", "Demo lane")

    def test_pet_requires_owner(self):
        with self.assertRaisesRegex(ValueError, "Owner"):
            self.pets.save("OWN888", "Demo", "Cat", "Indie", "2020-01-01", "Female")

    def test_vaccination_dates(self):
        service = VaccinationService(self.db)
        today = self.today.isoformat()
        for administered, due in ((self.tomorrow, self.tomorrow), (today, today)):
            with self.assertRaises(ValueError):
                service.save(self.pet.id, "Staff vaccine", administered, due)
        service.save(self.pet.id, "Staff vaccine", today, self.tomorrow)
        self.assertEqual(len(service.reminders()), 1)
        self.assertFalse(service.reminders(overdue=True))

    def test_newer_vaccination_supersedes_old_reminder(self):
        service = VaccinationService(self.db)
        old = (self.today - timedelta(days=10)).isoformat()
        overdue = (self.today - timedelta(days=1)).isoformat()
        service.save(self.pet.id, "Vaccine", old, overdue)
        service.save(self.pet.id, "vaccine", self.today.isoformat(), self.tomorrow)
        self.assertEqual(len(service.history(self.pet.id)), 2)
        self.assertFalse(service.reminders(overdue=True))

    def test_deletion_restrictions(self):
        with self.assertRaisesRegex(ValueError, "associated pets"):
            self.owners.delete(self.owner.id)
        self.book()
        with self.assertRaisesRegex(ValueError, "history"):
            self.pets.delete(self.pet.id)
        with self.assertRaisesRegex(ValueError, "referenced"):
            self.vets.delete(self.vet.id)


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
                "04", "01", "PET001", "VET001", today.isoformat(), "10:00", "General Consultation", "00",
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
            self.assertEqual(counts, [5, 8, 3, 20])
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


    def test_demo_menu_confirmation_and_persistent_ids(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            db = Storage(root / "data")
            cli = ClinicCLI(db, root / "reports")
            with patch("builtins.input", side_effect=["10", "12", "y", "0", "0"]), redirect_stdout(io.StringIO()):
                cli.run()
            original_ids = {item.id for item in db.all("appointments")}
            with patch("builtins.input", return_value="no"), redirect_stdout(io.StringIO()):
                cli.demo()
            self.assertEqual({item.id for item in db.all("appointments")}, original_ids)
            with patch("builtins.input", return_value="REPLACE"), redirect_stdout(io.StringIO()):
                cli.demo()
            new_ids = {item.id for item in Storage(root / "data").all("appointments")}
            self.assertEqual(len(new_ids), 20)
            self.assertTrue(original_ids.isdisjoint(new_ids))

    def test_all_menu_options_dispatch_with_valid_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            db = Storage(root / "data")
            load_demo(db)
            cli = ClinicCLI(db, root / "reports")
            today = date.today().isoformat()
            latest = db.all("appointments")[-1]
            missed = next(item for item in db.all("appointments") if item.status == "Missed")
            visit = db.all("visits")[0]
            vaccine = db.all("vaccinations")[0]
            bill = db.all("bills")[0]
            # Every submenu entry is selected. Blank edit responses keep displayed values.
            answers = [
                "invalid", "1", "1", "Extra Owner", "9876543210", "extra@example.invalid", "Lane",
                "2", "3", "extra", "4", "OWN006", "", "", "", "", "5", "OWN006", "y",
                "6", "OWN001", "0",
                "2", "1", "OWN001", "Extra Pet", "Dog", "Indie", "2020-01-01", "Male", "Tag",
                "2", "3", "cat", "4", "PET009", "", "", "", "", "", "", "",
                "5", "PET009", "y", "6", "PET001", "7", "PET001", "8", "PET001", "0",
                "3", "1", "Extra Vet", "General", "9876543210", "Monday", "09:00", "17:00",
                "2", "3", "general", "4", "VET004", "", "", "", "", "", "",
                "5", "VET004", "y", "6", "VET001", "7", "VET001", latest.date, "PET001", "0",
                "4", "1", "PET001", "VET001", latest.date, "09:30", "Follow-up",
                "2", "3", "APT021", "4", latest.date, "VET001", "", "", "",
                "5", "APT021", "", "", "", "10:00", "", "6", "APT021", "y",
                "7", missed.id, "Cancelled", "n", "8", today, "9", "VET001", latest.date, "", "0",
                "5", "2", "3", visit.appointment_id, "4", "PET001", "5", "6", visit.id, "", "", "", "", "0",
                "6", "1", "PET001", "Staff entry", today, latest.date, "2", "3", "PET001",
                "4", "demo", "5", vaccine.id, "", "", "", "", "6", "7", "0",
                "7", "2", bill.id, "4", "", "5", bill.appointment_id, "6", bill.id, "0",
                "8", "1", "Bath", "250", "2", "3", "Bath", "300", "4", "Bath", "y", "0",
                "9", "1", "2", "", "", "0", "10",
                "1", "", "", "", "2", "PET001", "", "3", "PET001", "", "4", "VET001", "",
                "5", today, "", "6", "", "", "", "7", "", "8", "", "9", "", "10", "", "", "",
                "11", "0", "0",
            ]
            display = io.StringIO()
            with patch("builtins.input", side_effect=answers) as prompt, redirect_stdout(display):
                cli.run()
            self.assertEqual(prompt.call_count, len(answers))
            errors = [line for line in display.getvalue().splitlines() if line.startswith("Error:")]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("whole number", errors[0])
            self.assertEqual(cli.appointments.get("APT021").status, "Cancelled")
            self.assertEqual(len(db.all("owners")), 5)
            self.assertEqual(len(db.all("pets")), 8)
            self.assertEqual(len(db.all("veterinarians")), 3)
