from dataclasses import replace
from datetime import datetime, timedelta

from config import DAYS, DURATION
from models import Appointment
from validators import day, existing, moment, overlaps, whole


def interval(appointment):
    start = moment(appointment.date, appointment.time)
    return start, start + timedelta(minutes=appointment.duration)


def fits_hours(vet, appointment):
    start, end = interval(appointment)
    return (DAYS[start.weekday()] in vet.days.split(", ")
            and moment(appointment.date, vet.start) <= start
            and end <= moment(appointment.date, vet.end))


class AppointmentService:
    def __init__(self, storage, now=datetime.now):
        self.storage = storage
        self.now = now

    def get(self, appointment_id):
        return existing(appointment_id, self.storage.all("appointments"), "Appointment")

    def find(self, **filters):
        return sorted((item for item in self.storage.all("appointments")
                       if all(not value or str(getattr(item, key)).casefold() == value.strip().casefold()
                              for key, value in filters.items())),
                      key=lambda item: (item.date, item.time, item.id))

    def _validate(self, appointment, vet, reservations):
        start, end = interval(appointment)
        if start < self.now():
            raise ValueError("Appointment cannot start in the past.")
        if not fits_hours(vet, appointment):
            raise ValueError("Appointment must fit within the veterinarian's working hours and days.")
        for other in reservations:
            if other.id == appointment.id:
                continue
            if other.vet_id == appointment.vet_id or other.pet_id == appointment.pet_id:
                if overlaps(start, end, *interval(other)):
                    raise ValueError(f"Appointment conflicts with {other.id} for this vet or pet.")

    def book(self, pet_id, vet_id, date, time, category, duration=DURATION, appointment_id=None):
        pet = existing(pet_id, self.storage.all("pets"), "Pet")
        vet = existing(vet_id, self.storage.all("veterinarians"), "Veterinarian")
        original = self.get(appointment_id) if appointment_id else None
        if original and original.status != "Scheduled":
            raise ValueError("Only scheduled appointments can be rescheduled.")
        service = next((record for record in self.storage.all("services")
                        if record.name.casefold() == category.strip().casefold()), None)
        if service is None or (not service.active and (not original or original.category != service.name)):
            raise ValueError("Select an active service category.")
        duration = whole(duration)
        if not 1 <= duration <= 1440:
            raise ValueError("Duration must be between 1 and 1440 minutes.")
        key = original.id if original else self.storage.next_id("appointments")
        item = Appointment(key, pet.id, vet.id, date, time, duration, service.name, "Scheduled")
        self._validate(item, vet, self.find(status="Scheduled"))
        return self.storage.put("appointments", item)

    def status(self, appointment_id, status):
        item = self.get(appointment_id)
        status = status.strip().title()
        if item.status != "Scheduled" or status not in ("Cancelled", "Missed"):
            raise ValueError("Scheduled appointments can be cancelled or marked missed. Record a visit to complete one.")
        if status == "Missed" and interval(item)[0] > self.now():
            raise ValueError("A future appointment cannot be marked missed.")
        return self.storage.put("appointments", replace(item, status=status))

    def slots(self, vet_id, date, duration=DURATION, pet_id=""):
        vet = existing(vet_id, self.storage.all("veterinarians"), "Veterinarian")
        pet = existing(pet_id, self.storage.all("pets"), "Pet").id if pet_id else ""
        duration = whole(duration)
        if not 1 <= duration <= 1440:
            raise ValueError("Duration must be between 1 and 1440 minutes.")
        if DAYS[day(date).weekday()] not in vet.days.split(", "):
            return []
        start, close = moment(date, vet.start), moment(date, vet.end)
        step = timedelta(minutes=duration)
        reservations = self.find(status="Scheduled", date=date)
        available = []
        while start + step <= close:
            item = Appointment("", pet, vet.id, date, start.strftime("%H:%M"), duration, "", "Scheduled")
            try:
                self._validate(item, vet, reservations)
            except ValueError:
                pass
            else:
                available.append((item.time, (start + step).strftime("%H:%M")))
            start += step
        return available
