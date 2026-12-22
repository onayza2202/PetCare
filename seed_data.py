"""Load fictional demo records explicitly, with dates relative to today."""
import argparse
from datetime import date, datetime, timedelta
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

from config import DATA, DAYS, DEFAULT_SERVICES
from services.appointment_service import AppointmentService
from services.billing_service import BillingService
from services.owner_service import OwnerService
from services.pet_service import PetService
from services.vaccination_service import VaccinationService
from services.vet_service import VetService
from services.visit_service import VisitService
from storage import SCHEMA, Storage, StorageError


def populate(storage, today):
    owners = OwnerService(storage)
    pets = PetService(storage)
    vets = VetService(storage)
    billing = BillingService(storage, lambda: today)
    visits = VisitService(storage, lambda: today)
    shots = VaccinationService(storage, lambda: today)
    names = ("Anika Rao", "Rohan Mehta", "Maya Nair", "Ishaan Shah", "Tara Das",
             "Neel Kumar", "Diya Sen", "Kabir Jain", "Riya Bose", "Dev Iyer")
    owner_ids = [owners.save(name, f"9000000{index:03d}", f"demo{index}@example.invalid",
                             f"{index + 1} Demo Lane, Fictional Bengaluru").id
                 for index, name in enumerate(names)]
    animals = [
        ("Milo", "Dog", "Indie"), ("Luna", "Cat", "Domestic Shorthair"),
        ("Pepper", "Rabbit", "Dutch"), ("Coco", "Dog", "Beagle"),
        ("Kiwi", "Bird", "Budgerigar"), ("Mocha", "Cat", "Persian"),
        ("Pip", "Guinea Pig", "American"), ("Oreo", "Rabbit", "Mini Rex"),
        ("Bruno", "Dog", "Labrador"), ("Socks", "Cat", "Domestic Shorthair"),
        ("Sunny", "Bird", "Cockatiel"), ("Nori", "Dog", "Indie"),
        ("Misty", "Cat", "Siamese"), ("Bean", "Guinea Pig", "Abyssinian"),
        ("Toffee", "Dog", "Cocker Spaniel"),
    ]
    pet_ids = [pets.save(owner_ids[index % len(owner_ids)], name, species, breed,
                         (today - timedelta(days=400 + index * 53)).isoformat(),
                         ("Female", "Male")[index % 2], f"Demo tag {index + 1:02d}").id
               for index, (name, species, breed) in enumerate(animals)]
    specialties = ("General Practice", "Small Animals", "Avian Care", "Dermatology", "Preventive Care")
    vet_ids = [vets.save(f"Dr. {name}", specialty, f"9111111{index:03d}", ", ".join(DAYS),
                         "09:00", "17:00").id
               for index, (name, specialty) in enumerate(zip(names[5:], specialties))]
    billing.category("Wellness Check", "450")
    categories = (*DEFAULT_SERVICES, "Wellness Check")

    for index in range(40):
        scheduled = today + timedelta(days=index - 30 if index < 30 else index - 29)
        # Replay booking at a time before the fictional appointment, using normal validation.
        booking = AppointmentService(storage, lambda: datetime.combine(
            scheduled - timedelta(days=1), datetime.min.time()))
        appointment = booking.book(pet_ids[index % 15], vet_ids[index % 5],
                                   scheduled.isoformat(), f"{9 + index % 7:02d}:00", categories[index % 5])
        if index >= 30:
            continue
        if index % 5 >= 3:
            AppointmentService(storage).status(appointment.id, ("Cancelled", "Missed")[index % 5 - 3])
            continue
        follow_up = (today + timedelta(days=index % 7)).isoformat() if index % 3 == 0 else ""
        visits.save(appointment.id, scheduled.isoformat(), "Fictional staff note. Visit documented.",
                    appointment.category, follow_up)
        bill = billing.bill(appointment.id, "50", "20")
        if index % 5 == 0:
            billing.pay(bill.id, bill.total, "UPI", f"DEMO-{index:03d}")
        elif index % 5 == 1:
            billing.pay(bill.id, "100", "Cash")

    for index, pet_id in enumerate(pet_ids[:9]):
        shots.save(pet_id, f"Demo vaccine entry {index + 1}",
                   (today - timedelta(days=90)).isoformat(),
                   (today + timedelta(days=index - 3)).isoformat())


def load_demo(storage):
    # Stage against a copy to retain historical ID counters. Publish only after all demo operations succeed.
    with TemporaryDirectory(prefix="petcare-demo-") as directory:
        target = Path(directory)
        for file in storage.directory.iterdir():
            if file.name in {f"{name}.csv" for name in ("owners", "pets", "veterinarians")} | {
                f"{name}.json" for name in SCHEMA
            } | {"id_counters.json"}:
                copy2(file, target / file.name)
        staging = Storage(target)
        staging.commit(**{name: Storage._defaults(name) for name in SCHEMA})
        populate(staging, date.today())
        storage.commit(**{name: staging.all(name) for name in SCHEMA})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    args = parser.parse_args()
    try:
        storage = Storage(args.data_dir)
        customized = storage.all("services") != Storage._defaults("services")
        if customized or any(storage.all(name) for name in SCHEMA if name != "services"):
            print(f"This replaces every clinic record and service setting in {storage.directory}.")
            if input("Type REPLACE to continue: ").strip() != "REPLACE":
                print("Existing records retained.")
                return 0
        load_demo(storage)
        print(f"Loaded 10 owners, 15 pets, 5 vets and 40 appointments into {storage.directory}.")
    except (KeyboardInterrupt, EOFError):
        print("\nDemo load ended.")
    except (StorageError, ValueError, OSError) as exc:
        print(f"Demo load failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
