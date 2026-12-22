from models import Owner
from utils import search
from validators import contact, email, existing, required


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
