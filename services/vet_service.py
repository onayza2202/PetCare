from config import DAYS
from models import Veterinarian
from utils import search
from validators import clock, contact, existing, required


class VetService:
    def __init__(self, storage):
        self.storage = storage

    def schedule(self, vet_id):
        vet = existing(vet_id, self.storage.all("veterinarians"), "Veterinarian")
        return sorted((item for item in self.storage.all("appointments") if item.vet_id == vet.id),
                      key=lambda item: (item.date, item.time, item.id))

    def find(self, query):
        return search(self.storage.all("veterinarians"), query, "id", "name", "specialization")

    def save(self, name, specialization, number, days, start, end, vet_id=None):
        from services.appointment_service import fits_hours

        selected = {value.strip().casefold() for value in days.split(",")}
        if not selected or selected - {value.casefold() for value in DAYS}:
            raise ValueError("Enter comma-separated weekday names.")
        if clock(start) >= clock(end):
            raise ValueError("End time must be later than start time.")
        key = (existing(vet_id, self.storage.all("veterinarians"), "Veterinarian").id
               if vet_id else self.storage.next_id("veterinarians"))
        vet = Veterinarian(key, required(name), required(specialization), contact(number),
                           ", ".join(value for value in DAYS if value.casefold() in selected),
                           start, end)
        if vet_id:
            for appointment in self.schedule(key):
                if appointment.status == "Scheduled" and not fits_hours(vet, appointment):
                    raise ValueError(f"Resolve scheduled appointment {appointment.id} before changing availability.")
        return self.storage.put("veterinarians", vet)

    def delete(self, vet_id):
        if self.schedule(vet_id):
            raise ValueError("Veterinarian is referenced by existing appointments.")
        self.storage.commit(veterinarians=[record for record in self.storage.all("veterinarians")
                                           if record.id.casefold() != vet_id.strip().casefold()])
