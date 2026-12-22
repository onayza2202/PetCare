from unittest.mock import patch

from services.visit_service import VisitService
from storage import Storage, StorageError, atomic_write
from tests import ClinicCase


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
