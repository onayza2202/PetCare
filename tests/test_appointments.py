from tests import ClinicCase
from services.visit_service import VisitService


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
        from config import DAYS
        from datetime import date
        index = date.fromisoformat(self.tomorrow).weekday()
        vet = self.vets.save("Dr. Demo", "General", "9876543210", DAYS[(index + 1) % 7], "09:00", "17:00")
        with self.assertRaisesRegex(ValueError, "working"):
            self.book(vet=vet)

    def test_overlap_same_vet(self):
        self.book(duration=45)
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.book("10:30", pet=self.add_pet())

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
