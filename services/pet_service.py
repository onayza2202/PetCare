from datetime import date

from models import Pet
from utils import search
from validators import day, existing, required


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
