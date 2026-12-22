from datetime import date

from appointments import fits_hours
from models import Owner, Pet, Veterinarian
from utils import DAYS, clock, contact, day, email, existing, required, search


class OwnerService:
    def __init__(self, storage):
        self.storage = storage

    def find(self, query):
        return search(self.storage.all("owners"), query, "id", "name", "contact")

    def pets(self, owner_id):
        owner = existing(owner_id, self.storage.all("owners"), "Owner")
        return [pet for pet in self.storage.all("pets") if pet.owner_id == owner.id]

    def save(self, name, number, mail, address, owner_id=None):
        key = (existing(owner_id, self.storage.all("owners"), "Owner").id if owner_id
               else self.storage.next_id("owners"))
        return self.storage.put("owners", Owner(key, required(name), contact(number),
                                                email(mail), required(address)))

    def delete(self, owner_id):
        if self.pets(owner_id):
            raise ValueError("Owner has associated pets. Reassign or remove those pets first.")
        self.storage.commit(owners=[owner for owner in self.storage.all("owners")
                                    if owner.id.casefold() != owner_id.strip().casefold()])


class PetService:
    def __init__(self, storage):
        self.storage = storage

    def get(self, pet_id):
        return existing(pet_id, self.storage.all("pets"), "Pet")

    def find(self, query):
        return search(self.storage.all("pets"), query, "id", "name", "owner_id", "species")

    def save(self, owner_id, name, species, breed, birth_date, gender, identification="", pet_id=None):
        owner = existing(owner_id, self.storage.all("owners"), "Owner")
        if day(birth_date) > date.today():
            raise ValueError("Birth date cannot be in the future.")
        key = self.get(pet_id).id if pet_id else self.storage.next_id("pets")
        return self.storage.put("pets", Pet(key, owner.id, required(name), required(species),
                                           required(breed), birth_date, required(gender),
                                           identification.strip()))

    def delete(self, pet_id):
        pet = self.get(pet_id)
        if any(record.pet_id == pet.id for name in ("appointments", "vaccinations")
               for record in self.storage.all(name)):
            raise ValueError("Pet has appointment, visit or vaccination history.")
        self.storage.commit(pets=[record for record in self.storage.all("pets") if record != pet])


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
