from datetime import timedelta
from tests import ClinicCase
from services.vaccination_service import VaccinationService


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
