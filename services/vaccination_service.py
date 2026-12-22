from datetime import date, timedelta

from config import REMINDER_DAYS
from models import Vaccination
from utils import search
from validators import day, existing, required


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
