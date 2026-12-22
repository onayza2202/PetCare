import argparse
from datetime import date
from functools import partial
from pathlib import Path

from config import DATA, DURATION, REPORTS
from services.analytics_service import AnalyticsService
from services.appointment_service import AppointmentService
from services.billing_service import BillingService
from services.owner_service import OwnerService
from services.pet_service import PetService
from services.report_service import ReportService, TITLES
from services.vaccination_service import VaccinationService
from services.vet_service import VetService
from services.visit_service import VisitService
from storage import Storage, StorageError
from utils import record_table, table
from validators import day, existing, menu, required


def heading(title):
    print(f"\n{'=' * 54}\n{title:^54}\n{'=' * 54}")


def ask(label, default=None):
    suffix = f" [{default}]" if default is not None else ""
    value = input(f"{label}{suffix}: ").strip()
    return str(default) if not value and default is not None else value


def confirm(message):
    return ask(f"{message} (y/N)").casefold() in ("y", "yes")


def show(records):
    print(record_table(records))


def saved(record):
    print(f"Saved {getattr(record, 'id', None) or record.name}.")


def dates():
    return ask("From date YYYY-MM-DD (optional)"), ask("Through date YYYY-MM-DD (optional)")


class ClinicCLI:
    def __init__(self, storage, reports=REPORTS):
        self.storage = storage
        self.owners = OwnerService(storage)
        self.pets = PetService(storage)
        self.vets = VetService(storage)
        self.appointments = AppointmentService(storage)
        self.visits = VisitService(storage)
        self.vaccinations = VaccinationService(storage)
        self.billing = BillingService(storage)
        self.analytics = AnalyticsService(storage)
        self.reports = ReportService(storage, reports)

    def choose(self, title, options, exit_label="Back"):
        while True:
            heading(title)
            for index, (label, _) in enumerate(options, 1):
                print(f"  {index:02d}. {label}")
            print(f"  00. {exit_label}")
            try:
                choice = menu(ask("Enter your choice"), range(len(options) + 1))
                if not choice:
                    return
                options[choice - 1][1]()
            except (ValueError, OSError, StorageError) as exc:
                print(f"Error: {exc}")

    def run(self):
        heading("PETCARE")
        print("Veterinary Clinic Appointment & Pet Records System")
        self.choose("MAIN MENU", [
            ("Pet Owner Management", self.owner_menu), ("Pet Management", self.pet_menu),
            ("Veterinarian Management", self.vet_menu), ("Appointment Management", self.appointment_menu),
            ("Consultation and Visit Records", self.visit_menu), ("Vaccination Management", self.vaccination_menu),
            ("Billing and Payments", self.billing_menu), ("Service Category Management", self.category_menu),
            ("Clinic Analytics Dashboard", self.analytics_menu), ("Reports and Data Management", self.report_menu),
        ], "Exit")

    def list_records(self, name):
        show(self.storage.all(name))

    def get(self, name, label):
        return existing(ask(label), self.storage.all(name), label)

    @staticmethod
    def form(fields, original=None):
        return [ask(label, getattr(original, field) if original else default)
                for label, field, default in fields]

    def edit(self, name, label, handler, fields, update=False):
        original = self.get(name, label) if update else None
        values = self.form(fields, original)
        if original:
            values.append(original.id)
        saved(handler(*values))

    @staticmethod
    def delete(label, handler):
        key = required(ask(label))
        if confirm(f"Delete {key}"):
            handler(key)
            print(f"Deleted {key.upper()}.")

    def owner_menu(self):
        fields = [("Name", "name", None), ("Contact number", "contact", None),
                  ("Email", "email", None), ("Address", "address", None)]
        edit = partial(self.edit, "owners", "Owner ID", self.owners.save, fields)
        self.choose("PET OWNERS", [
            ("Register owner", edit), ("List owners", partial(self.list_records, "owners")),
            ("Search owners", lambda: show(self.owners.find(ask("ID, name or contact")))),
            ("Update owner", partial(edit, update=True)),
            ("Delete owner", partial(self.delete, "Owner ID", self.owners.delete)),
            ("List an owner's pets", lambda: show(self.owners.pets(ask("Owner ID")))),
        ])

    def pet_menu(self):
        fields = [("Owner ID", "owner_id", None), ("Pet name", "name", None),
                  ("Species", "species", None), ("Breed", "breed", None),
                  ("Date of birth YYYY-MM-DD", "birth_date", None), ("Gender", "gender", None),
                  ("Identification details (optional)", "identification", None)]
        edit = partial(self.edit, "pets", "Pet ID", self.pets.save, fields)
        self.choose("PETS", [
            ("Register pet", edit), ("List pets", partial(self.list_records, "pets")),
            ("Search pets", lambda: show(self.pets.find(ask("ID, name, owner ID or species")))),
            ("Update pet", partial(edit, update=True)),
            ("Delete pet", partial(self.delete, "Pet ID", self.pets.delete)),
            ("Show complete pet profile", self.profile),
            ("Show visit history", lambda: show(self.visits.history(ask("Pet ID")))),
            ("Show vaccination history", lambda: show(self.vaccinations.history(ask("Pet ID")))),
        ])

    def profile(self):
        pet = self.pets.get(ask("Pet ID"))
        owner = existing(pet.owner_id, self.storage.all("owners"), "Owner")
        print(table(("Field", "Value"), [*pet.to_dict().items(),
                                          ("Age (completed years)", pet.age(date.today())),
                                          ("Owner", owner.name), ("Owner contact", owner.contact)]))

    def vet_menu(self):
        fields = [("Name", "name", None), ("Specialization", "specialization", None),
                  ("Contact number", "contact", None), ("Working days (comma-separated full names)", "days", None),
                  ("Working start HH:MM", "start", None), ("Working end HH:MM", "end", None)]
        edit = partial(self.edit, "veterinarians", "Veterinarian ID", self.vets.save, fields)
        self.choose("VETERINARIANS", [
            ("Register veterinarian", edit), ("List veterinarians", partial(self.list_records, "veterinarians")),
            ("Search veterinarians", lambda: show(self.vets.find(ask("ID, name or specialization")))),
            ("Update veterinarian and availability", partial(edit, update=True)),
            ("Delete veterinarian", partial(self.delete, "Veterinarian ID", self.vets.delete)),
            ("Show veterinarian schedule", lambda: show(self.vets.schedule(ask("Veterinarian ID")))),
            ("Show available slots", self.slots),
        ])

    def slots(self):
        print(table(("Start", "End"), self.appointments.slots(
            ask("Veterinarian ID"), ask("Date YYYY-MM-DD"), ask("Duration in minutes", DURATION),
            ask("Pet ID (optional)"))))

    def appointment_menu(self):
        fields = [("Pet ID", "pet_id", None), ("Veterinarian ID", "vet_id", None),
                  ("Appointment date YYYY-MM-DD", "date", None), ("Start time HH:MM", "time", None),
                  ("Service category", "category", None), ("Duration in minutes", "duration", DURATION)]
        edit = partial(self.edit, "appointments", "Appointment ID", self.appointments.book, fields)
        self.choose("APPOINTMENTS", [
            ("Schedule appointment", edit), ("List appointments", lambda: show(self.appointments.find())),
            ("Find by appointment ID", lambda: show([self.appointments.get(ask("Appointment ID"))])),
            ("Filter appointments", self.filter_appointments),
            ("Reschedule appointment", partial(edit, update=True)),
            ("Cancel appointment", partial(self.appointment_status, "Cancelled")),
            ("Update appointment status", self.appointment_status),
            ("Show daily appointments", lambda: show(self.appointments.find(
                date=day(ask("Date YYYY-MM-DD")).isoformat()))),
            ("Show available slots", self.slots),
        ])

    def filter_appointments(self):
        date_text = ask("Date YYYY-MM-DD (optional)")
        if date_text:
            day(date_text)
        show(self.appointments.find(date=date_text, vet_id=ask("Vet ID (optional)"),
                                    pet_id=ask("Pet ID (optional)"), category=ask("Category (optional)"),
                                    status=ask("Status (optional)")))

    def appointment_status(self, status=None):
        item = self.appointments.get(ask("Appointment ID"))
        status = status or ask("New status (Cancelled or Missed, record a visit for Completed)")
        if confirm(f"Change {item.id} to {status}"):
            saved(self.appointments.status(item.id, status))

    def visit_menu(self):
        self.choose("VISITS AND CONSULTATIONS", [
            ("Record visit and complete appointment", self.visit_form),
            ("List visits", partial(self.list_records, "visits")),
            ("Find by appointment ID", self.visits_for_appointment),
            ("Find by pet ID / pet history", lambda: show(self.visits.history(ask("Pet ID")))),
            ("Show upcoming follow-ups", lambda: show(self.visits.upcoming())),
            ("Update visit details", partial(self.visit_form, update=True)),
        ])

    def visits_for_appointment(self):
        item = self.appointments.get(ask("Appointment ID"))
        show([visit for visit in self.storage.all("visits") if visit.appointment_id == item.id])

    def visit_form(self, update=False):
        original = self.get("visits", "Visit ID") if update else None
        appointment_id = original.appointment_id if original else ask("Appointment ID")
        fields = [("Visit date YYYY-MM-DD", "date", date.today().isoformat()),
                  ("Staff notes", "notes", None), ("Service provided", "service", None),
                  ("Follow-up YYYY-MM-DD (optional, type - to clear)", "follow_up", None)]
        visit_date, notes, service, follow_up = self.form(fields, original)
        saved(self.visits.save(appointment_id, visit_date, notes, service,
                               "" if follow_up == "-" else follow_up, original.id if original else None))

    def vaccination_menu(self):
        fields = [("Pet ID", "pet_id", None), ("Vaccine name", "vaccine", None),
                  ("Administration date YYYY-MM-DD", "administered", None),
                  ("Next due date YYYY-MM-DD", "due", None)]
        edit = partial(self.edit, "vaccinations", "Record ID", self.vaccinations.save, fields)
        self.choose("VACCINATIONS", [
            ("Add vaccination record", edit), ("List vaccinations", partial(self.list_records, "vaccinations")),
            ("Show pet vaccination history", lambda: show(self.vaccinations.history(ask("Pet ID")))),
            ("Search vaccinations", lambda: show(self.vaccinations.find(ask("Record ID, pet ID or vaccine")))),
            ("Update vaccination record", partial(edit, update=True)),
            ("Show upcoming vaccinations", lambda: show(self.vaccinations.reminders())),
            ("Show overdue vaccinations", lambda: show(self.vaccinations.reminders(overdue=True))),
        ])

    def billing_menu(self):
        self.choose("BILLING AND PAYMENTS", [
            ("Generate bill", lambda: saved(self.billing.bill(
                ask("Appointment ID"), ask("Additional fees INR", "0"), ask("Discount INR", "0")))),
            ("Show invoice", lambda: print(self.billing.invoice(ask("Bill ID")))),
            ("Record payment", lambda: saved(self.billing.pay(
                ask("Bill ID"), ask("Amount INR"), ask("Method (Cash, UPI, Card, Bank Transfer)"),
                ask("Transaction reference (optional)")))),
            ("List bills by payment status", lambda: show(self.billing.find(
                status=ask("Paid, Unpaid or Partially Paid (blank for all)")))),
            ("Search bills", lambda: show(self.billing.find(ask("Bill, appointment or pet ID")))),
            ("Export invoice as TXT", self.export_invoice),
        ])

    def export_invoice(self):
        bill = self.get("bills", "Bill ID")
        print(f"Exported {self.reports.write_text('Invoice ' + bill.id, self.billing.invoice(bill.id))}")

    def category_menu(self):
        self.choose("SERVICE CATEGORIES", [
            ("Add category", lambda: saved(self.billing.category(ask("Category name"), ask("Price INR")))),
            ("List categories", partial(self.list_records, "services")),
            ("Update price", lambda: saved(self.billing.category(ask("Category name"), ask("Price INR"), "price"))),
            ("Deactivate category", self.deactivate),
        ])

    def deactivate(self):
        name = required(ask("Category name"))
        if confirm(f"Deactivate {name}"):
            saved(self.billing.category(name, action="deactivate"))

    def analytics_menu(self):
        self.choose("CLINIC ANALYTICS", [
            ("Show full dashboard", lambda: print(self.analytics.dashboard(self.analytics.calculate()))),
            ("Filter dashboard by date range", lambda: print(self.analytics.dashboard(self.analytics.calculate(*dates())))),
        ])

    def report_menu(self):
        options = [(title, partial(self.report, index)) for index, title in enumerate(TITLES, 1)]
        options.append(("Show data and report locations", lambda: print(
            f"Data: {self.storage.directory}\nReports: {self.reports.directory}")))
        self.choose("REPORTS AND DATA MANAGEMENT", options)

    def report(self, number):
        prompts = {2: "Pet ID", 3: "Pet ID", 4: "Veterinarian ID", 5: "Date YYYY-MM-DD"}
        key = ask(prompts[number]) if number in prompts else ""
        start, end = dates() if number in (1, 6, 10) else ("", "")
        report = self.reports.build(number, key, start, end)
        print(self.reports.display(*report))
        extension = ask("Export TXT or CSV (blank to return)").casefold()
        if extension:
            print(f"Exported {self.reports.export(*report, extension)}")


def main():
    parser = argparse.ArgumentParser(description="PetCare clinic management")
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS)
    args = parser.parse_args()
    try:
        ClinicCLI(Storage(args.data_dir), args.reports_dir).run()
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
    except StorageError as exc:
        print(f"PetCare could not start. {exc}")
        return 1
    return 0


if __name__ == "__main__":
    if main():
        raise SystemExit(1)
