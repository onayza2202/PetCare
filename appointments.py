from dataclasses import replace
from datetime import date, datetime, timedelta

from models import Appointment, Vaccination, Visit
from utils import DAYS, DURATION, REMINDER_DAYS, day, existing, moment, overlaps, required, search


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

    def book(self, pet_id, vet_id, date, time, category, appointment_id=None):
        pet = existing(pet_id, self.storage.all("pets"), "Pet")
        vet = existing(vet_id, self.storage.all("veterinarians"), "Veterinarian")
        original = self.get(appointment_id) if appointment_id else None
        if original and original.status != "Scheduled":
            raise ValueError("Only scheduled appointments can be rescheduled.")
        service = next((record for record in self.storage.all("services")
                        if record.name.casefold() == category.strip().casefold()), None)
        if service is None or (not service.active and (not original or original.category != service.name)):
            raise ValueError("Select an active service category.")
        key = original.id if original else self.storage.next_id("appointments")
        item = Appointment(key, pet.id, vet.id, date, time, DURATION, service.name, "Scheduled")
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

    def slots(self, vet_id, date, pet_id=""):
        vet = existing(vet_id, self.storage.all("veterinarians"), "Veterinarian")
        pet = existing(pet_id, self.storage.all("pets"), "Pet").id if pet_id else ""
        if DAYS[day(date).weekday()] not in vet.days.split(", "):
            return []
        start, close = moment(date, vet.start), moment(date, vet.end)
        step = timedelta(minutes=DURATION)
        reservations = self.find(status="Scheduled", date=date)
        available = []
        while start + step <= close:
            item = Appointment("", pet, vet.id, date, start.strftime("%H:%M"), DURATION, "", "Scheduled")
            try:
                self._validate(item, vet, reservations)
            except ValueError:
                pass
            else:
                available.append((item.time, (start + step).strftime("%H:%M")))
            start += step
        return available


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


class VaccinationService:
    def __init__(self, storage, today=date.today):
        self.storage = storage
        self.today = today

    def save(self, pet_id, vaccine, administered, due, record_id=None):
        pet = existing(pet_id, self.storage.all("pets"), "Pet")
        if day(administered) > self.today():
            raise ValueError("Administration date cannot be in the future.")
        if day(due) <= day(administered):
            raise ValueError("Next due date must be after administration.")
        key = (existing(record_id, self.storage.all("vaccinations"), "Vaccination").id
               if record_id else self.storage.next_id("vaccinations"))
        return self.storage.put("vaccinations", Vaccination(key, pet.id, required(vaccine),
                                                           administered, due))

    def history(self, pet_id):
        pet = existing(pet_id, self.storage.all("pets"), "Pet")
        return sorted((item for item in self.storage.all("vaccinations") if item.pet_id == pet.id),
                      key=lambda item: (item.administered, item.id))

    def find(self, query):
        return search(self.storage.all("vaccinations"), query, "id", "pet_id", "vaccine")

    def reminders(self, overdue=False):
        today = self.today()
        limit = today + timedelta(days=REMINDER_DAYS)
        records = self.storage.all("vaccinations")
        # A newer administration for the same pet and vaccine supersedes the old reminder.
        latest = {}
        for item in sorted(records, key=lambda item: (item.administered, int(item.id[3:]))):
            latest[item.pet_id, item.vaccine.casefold()] = item
        return sorted((item for item in latest.values()
                       if (day(item.due) < today if overdue else today <= day(item.due) <= limit)),
                      key=lambda item: (item.due, item.id))
