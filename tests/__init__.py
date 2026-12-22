from datetime import date, datetime, timedelta
from tempfile import TemporaryDirectory
from unittest import TestCase

from config import DAYS
from services.appointment_service import AppointmentService
from services.owner_service import OwnerService
from services.pet_service import PetService
from services.vet_service import VetService
from storage import Storage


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

    def book(self, time="10:00", duration=30, pet=None, vet=None, date=None, key=None):
        return self.appointments.book((pet or self.pet).id, (vet or self.vet).id,
                                      date or self.tomorrow, time, "General Consultation", duration, key)

    def complete(self):
        from services.visit_service import VisitService
        item = self.book(date=self.today.isoformat())
        VisitService(self.db).save(item.id, self.today.isoformat(), "Staff note", "General Consultation")
        return item
