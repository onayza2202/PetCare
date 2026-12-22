from dataclasses import replace
from datetime import date, timedelta

from config import REMINDER_DAYS
from models import Visit
from validators import day, existing, required


class VisitService:
    def __init__(self, storage, today=date.today):
        self.storage = storage
        self.today = today

    def save(self, appointment_id, visit_date, notes, service, follow_up="", visit_id=None):
        appointments = self.storage.all("appointments")
        appointment = existing(appointment_id, appointments, "Appointment")
        visits = self.storage.all("visits")
        original = existing(visit_id, visits, "Visit") if visit_id else None
        if original:
            if original.appointment_id != appointment.id:
                raise ValueError("A visit cannot be moved to another appointment.")
        elif any(visit.appointment_id == appointment.id for visit in visits):
            raise ValueError("This appointment already has a visit.")
        elif appointment.status != "Scheduled":
            raise ValueError("Only scheduled appointments can create a visit.")
        recorded = day(visit_date)
        if not day(appointment.date) <= recorded <= self.today():
            raise ValueError("Visit date must be between the appointment date and today.")
        if follow_up and day(follow_up) <= recorded:
            raise ValueError("Follow-up date must be after the visit date.")
        key = original.id if original else self.storage.next_id("visits")
        visit = Visit(key, appointment.id, visit_date, required(notes), required(service), follow_up)
        if original:
            return self.storage.put("visits", visit)
        self.storage.commit(visits=[*visits, visit], appointments=[
            replace(item, status="Completed") if item == appointment else item
            for item in appointments])
        return visit

    def history(self, pet_id):
        pet = existing(pet_id, self.storage.all("pets"), "Pet")
        keys = {item.id for item in self.storage.all("appointments") if item.pet_id == pet.id}
        return sorted((item for item in self.storage.all("visits") if item.appointment_id in keys),
                      key=lambda item: (item.date, item.id))

    def upcoming(self):
        today = self.today()
        limit = today + timedelta(days=REMINDER_DAYS)
        return sorted((item for item in self.storage.all("visits")
                       if item.follow_up and today <= day(item.follow_up) <= limit),
                      key=lambda item: item.follow_up)
