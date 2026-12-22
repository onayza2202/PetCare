from collections import Counter, defaultdict
from statistics import mean

from config import STATUSES
from services.billing_service import ZERO
from services.vaccination_service import VaccinationService
from services.visit_service import VisitService
from validators import date_range, day


def leaders(counts, choose=max):
    if not counts:
        return []
    target = choose(counts.values())
    return sorted(key for key, count in counts.items() if count == target)


class AnalyticsService:
    def __init__(self, storage):
        self.storage = storage

    def calculate(self, start="", end=""):
        start, end = date_range(start, end)

        def within(value):
            return (not start or value >= start) and (not end or value <= end)

        appointments = [item for item in self.storage.all("appointments") if within(item.date)]
        bills = [item for item in self.storage.all("bills") if within(item.date)]
        payments = defaultdict(lambda: ZERO)
        for item in self.storage.all("payments"):
            if not end or item.date <= end:
                payments[item.bill_id] += item.amount
        veterinarians = {item.id: f"{item.name} ({item.id})" for item in self.storage.all("veterinarians")}
        statuses = Counter(item.status for item in appointments)
        workload = Counter(dict.fromkeys(veterinarians.values(), 0))
        by_vet = workload.copy()
        completed = workload.copy()
        for item in appointments:
            label = veterinarians[item.vet_id]
            by_vet[label] += 1
            if item.status != "Cancelled":
                workload[label] += 1
            if item.status == "Completed":
                completed[label] += 1

        categories = Counter(item.category for item in appointments)
        days = Counter(day(item.date).strftime("%A") for item in appointments)
        hours = Counter(item.time[:2] + ":00" for item in appointments)
        billed_by = defaultdict(list)
        collected_by = defaultdict(lambda: ZERO)
        for bill in bills:
            billed_by[bill.category].append(bill.total)
            collected_by[bill.category] += payments[bill.id]

        total = len(appointments)
        billed = sum((bill.total for bill in bills), ZERO)
        collected = sum(collected_by.values(), ZERO)
        shots = VaccinationService(self.storage)
        visits = VisitService(self.storage)
        return {
            "owners": len(self.storage.all("owners")),
            "pets": len(self.storage.all("pets")),
            "veterinarians": len(veterinarians),
            "appointments": total,
            "statuses": {status: statuses[status] for status in STATUSES},
            "completion": 100 * statuses["Completed"] / total if total else 0,
            "cancellation": 100 * statuses["Cancelled"] / total if total else 0,
            "popular": leaders(categories),
            "by_vet": by_vet,
            "completed_by_vet": completed,
            "workload": workload,
            "highest": leaders(workload),
            "lowest": leaders(workload, min),
            "days": days,
            "hours": hours,
            "peak_days": leaders(days),
            "peak_hours": leaders(hours),
            "billed": billed,
            "collected": collected,
            "outstanding": billed - collected,
            "average": mean([bill.total for bill in bills]) if bills else ZERO,
            "services": [(key, sum(billed_by[key], ZERO), collected_by[key], mean(billed_by[key]))
                         for key in sorted(billed_by)],
            "upcoming_vaccinations": [item for item in shots.reminders() if within(item.due)],
            "overdue_vaccinations": [item for item in shots.reminders(overdue=True) if within(item.due)],
            "follow_ups": [item for item in visits.upcoming() if within(item.follow_up)],
        }

    @staticmethod
    def summary_rows(data):
        labels = ("owners", "pets", "veterinarians", "appointments")
        for label in labels:
            yield "Clinic", label.title(), data[label]
        for status, count in data["statuses"].items():
            yield "Appointments", status, count
        yield "Appointments", "Completion percentage", f"{data['completion']:.2f}%"
        yield "Appointments", "Cancellation percentage", f"{data['cancellation']:.2f}%"
        for title, key in (("Most requested category", "popular"), ("Highest workload", "highest"),
                           ("Lowest workload", "lowest"), ("Peak weekdays", "peak_days"),
                           ("Peak start hours", "peak_hours")):
            yield "Rankings", title, ", ".join(data[key]) or "No records"
        for key, label in (("by_vet", "Vet appointments"), ("completed_by_vet", "Vet completed"),
                           ("workload", "Vet workload (non-cancelled)"),
                           ("days", "Appointment weekdays"), ("hours", "Appointment start hours")):
            for name, count in sorted(data[key].items()):
                yield label, name, count
        for key in ("billed", "collected", "outstanding", "average"):
            yield "Financials (INR)", key.title(), f"{data[key]:.2f}"
        for name, billed, collected, average in data["services"]:
            yield "Services (INR)", name, f"Billed {billed:.2f} | Collected {collected:.2f} | Average {average:.2f}"
        for key, label in (("upcoming_vaccinations", "Upcoming vaccinations"),
                           ("overdue_vaccinations", "Overdue vaccinations"),
                           ("follow_ups", "Upcoming follow-ups")):
            yield "Reminders", label, len(data[key])
            for item in data[key]:
                details = (f"{item.pet_id} | {item.vaccine} | {item.due}" if hasattr(item, "due")
                           else f"{item.appointment_id} | {item.follow_up}")
                yield label, item.id, details

    @classmethod
    def dashboard(cls, data):
        lines = ["PETCARE CLINIC ANALYTICS", "=" * 52]
        current = None
        for section, label, value in cls.summary_rows(data):
            if current != section:
                lines.extend(("", section.upper()))
                current = section
            chart = ""
            if section in ("Appointments", "Vet workload (non-cancelled)",
                           "Appointment weekdays", "Appointment start hours") and isinstance(value, int):
                chart = "  " + "#" * min(value, 30)
            lines.append(f"{label:<32} {value}{chart}")
        return "\n".join(lines)
