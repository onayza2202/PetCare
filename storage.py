import csv
import io
import json
import os
from dataclasses import fields
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile

from config import DATA, DEFAULT_SERVICES, STATUSES, METHODS
from models import (Owner, Pet, Veterinarian, Appointment, Visit, Vaccination,
                    Bill, Payment, ServiceCategory)
from validators import day, clock, unique

SCHEMA = {
    "owners": (Owner, "OWN"), "pets": (Pet, "PET"),
    "veterinarians": (Veterinarian, "VET"), "appointments": (Appointment, "APT"),
    "visits": (Visit, "VIS"), "vaccinations": (Vaccination, "VAC"),
    "bills": (Bill, "BIL"), "payments": (Payment, "PAY"),
    "services": (ServiceCategory, ""),
}
CSV_TABLES = {"owners", "pets", "veterinarians"}


class StorageError(Exception):
    pass


def atomic_write(path, content):
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Storage:
    """Single-session repository. A journal makes cross-file changes recoverable."""

    def __init__(self, directory=DATA):
        self.directory = Path(directory)
        self._journal = self.directory / ".transaction.json"
        self._counter_path = self.directory / "id_counters.json"
        self._blocked = False
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._recover()
            self._tables = {}
            missing = {}
            for name in SCHEMA:
                path = self._path(name)
                if path.exists():
                    self._tables[name] = self._decode(name, path.read_text(encoding="utf-8-sig"))
                else:
                    self._tables[name] = self._defaults(name)
                    missing[name] = self._encode(name, self._tables[name])
            self._counters = (json.loads(self._counter_path.read_text(encoding="utf-8"))
                              if self._counter_path.exists() else {})
            prefixes = {prefix for _, prefix in SCHEMA.values() if prefix}
            if not isinstance(self._counters, dict) or any(
                key not in prefixes or type(value) is not int or value < 0
                for key, value in self._counters.items()
            ):
                raise ValueError("Invalid ID counters.")
            if missing and self._counters and any(
                self._counters.get(SCHEMA[name][1], 0) for name in missing
            ):
                raise ValueError("Previously used record file is missing. Restore it from backup.")
            self._check(self._tables)
            if missing:
                self._write(missing)
        except (OSError, ValueError, TypeError, InvalidOperation) as exc:
            raise StorageError(f"Could not open {self.directory}: {exc}") from exc

    def _path(self, name):
        return self.directory / (name + (".csv" if name in CSV_TABLES else ".json"))

    @staticmethod
    def _defaults(name):
        return ([ServiceCategory(label, Decimal(price), True)
                 for label, price in DEFAULT_SERVICES.items()] if name == "services" else [])

    @staticmethod
    def _decode(name, content):
        model, _ = SCHEMA[name]
        if name in CSV_TABLES:
            reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
            try:
                if reader.fieldnames != [field.name for field in fields(model)]:
                    raise ValueError("Invalid CSV header.")
                rows = list(reader)
            except csv.Error as exc:
                raise ValueError(str(exc)) from exc
        else:
            rows = json.loads(content)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"Invalid {name} record format.")
        return [model.from_dict(row) for row in rows]

    @staticmethod
    def _encode(name, records):
        rows = [record.to_dict() for record in records]
        if name not in CSV_TABLES:
            return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
        sink = io.StringIO(newline="")
        writer = csv.DictWriter(sink, [field.name for field in fields(SCHEMA[name][0])])
        writer.writeheader()
        writer.writerows(rows)
        return sink.getvalue()

    def _recover(self):
        if not self._journal.exists():
            return
        payload = json.loads(self._journal.read_text(encoding="utf-8"))
        allowed = {self._path(name).name for name in SCHEMA} | {self._counter_path.name}
        if not isinstance(payload, dict) or any(
            key not in allowed or not isinstance(value, str) for key, value in payload.items()
        ):
            raise ValueError("Invalid transaction journal.")
        for filename, content in payload.items():
            if filename != self._counter_path.name:
                self._decode(Path(filename).stem, content)
        for filename, content in payload.items():
            atomic_write(self.directory / filename, content)
        self._journal.unlink()

    def _write(self, changes, counters=None):
        payload = {self._path(name).name: content for name, content in changes.items()}
        if counters is not None:
            payload[self._counter_path.name] = json.dumps(counters, indent=2)
        try:
            atomic_write(self._journal, json.dumps(payload, ensure_ascii=False))
            self._recover()
        except (OSError, ValueError) as exc:
            self._blocked = True
            raise StorageError("Save could not finish. Restart PetCare before continuing.") from exc

    def all(self, name):
        if self._blocked:
            raise StorageError("Restart PetCare to recover the pending save.")
        return list(self._tables[name])

    def next_id(self, name):
        _, prefix = SCHEMA[name]
        highest = max((int(record.id[len(prefix):]) for record in self.all(name)), default=0)
        return f"{prefix}{max(highest, self._counters.get(prefix, 0)) + 1:03d}"

    def commit(self, **changes):
        if self._blocked:
            raise StorageError("Restart PetCare to recover the pending save.")
        updated = {**self._tables, **changes}
        self._check(updated)
        counters = self._counters.copy()
        for name, records in changes.items():
            _, prefix = SCHEMA[name]
            if prefix:
                # Keep the high-water mark even when the highest record is deleted.
                for record in [*self._tables[name], *records]:
                    counters[prefix] = max(counters.get(prefix, 0), int(record.id[len(prefix):]))
        self._write({name: self._encode(name, records) for name, records in changes.items()}, counters)
        self._tables = updated
        self._counters = counters

    def put(self, name, record):
        records = self.all(name)
        self.commit(**{name: [old for old in records if old.id != record.id] + [record]})
        return record

    @staticmethod
    def _check(tables):
        index = {}
        for name, (model, prefix) in SCHEMA.items():
            index[name] = {}
            for record in tables[name]:
                model.from_dict(record.to_dict())
                key = record.id if prefix else record.name.casefold()
                if prefix and (not key.startswith(prefix) or not key[len(prefix):].isascii()
                               or not key[len(prefix):].isdigit() or int(key[len(prefix):]) < 1
                               or key != f"{prefix}{int(key[len(prefix):]):03d}"):
                    raise ValueError(f"Invalid ID {key}.")
                index[name][unique(key, index[name])] = record

        def reference(record, field, target):
            key = getattr(record, field)
            if key not in index[target]:
                raise ValueError(f"{record.id} references missing {target} record {key}.")
            return index[target][key]

        for pet in tables["pets"]:
            reference(pet, "owner_id", "owners")
            day(pet.birth_date)
        for vet in tables["veterinarians"]:
            if clock(vet.start) >= clock(vet.end):
                raise ValueError("Invalid working hours.")
        for appointment in tables["appointments"]:
            reference(appointment, "pet_id", "pets")
            reference(appointment, "vet_id", "veterinarians")
            day(appointment.date)
            clock(appointment.time)
            if (appointment.category.casefold() not in index["services"]
                    or appointment.status not in STATUSES or not 1 <= appointment.duration <= 1440):
                raise ValueError("Invalid appointment details.")
        for name in ("visits", "bills"):
            recorded = set()
            for record in tables[name]:
                appointment = reference(record, "appointment_id", "appointments")
                recorded.add(unique(appointment.id, recorded))
                if appointment.status != "Completed":
                    raise ValueError("Visits and bills require a completed appointment.")
                day(record.date)
                if name == "visits" and record.follow_up and day(record.follow_up) <= day(record.date):
                    raise ValueError("Invalid visit follow-up date.")
                if name == "bills" and (record.category != appointment.category
                                       or record.total != record.base + record.fees - record.discount):
                    raise ValueError("Inconsistent bill amount or service category.")
        for record in tables["vaccinations"]:
            reference(record, "pet_id", "pets")
            if day(record.due) <= day(record.administered):
                raise ValueError("Invalid vaccination dates.")
        collected = {}
        for record in tables["payments"]:
            reference(record, "bill_id", "bills")
            day(record.date)
            if record.amount <= 0 or record.method not in METHODS:
                raise ValueError("Invalid payment.")
            collected[record.bill_id] = collected.get(record.bill_id, Decimal("0.00")) + record.amount
        for bill in tables["bills"]:
            paid = collected.get(bill.id, Decimal("0.00"))
            expected = "Paid" if paid == bill.total else "Partially Paid" if paid else "Unpaid"
            if paid > bill.total or bill.status != expected:
                raise ValueError("Bill and payment records do not reconcile.")
