from dataclasses import asdict, dataclass, fields
from decimal import Decimal


class Record:
    def to_dict(self):
        return {key: str(value) if isinstance(value, Decimal) else value
                for key, value in asdict(self).items()}

    @classmethod
    def from_dict(cls, row):
        if set(row) != {field.name for field in fields(cls)}:
            raise ValueError("Unexpected record fields.")
        values = {}
        for field in fields(cls):
            value = row[field.name]
            if field.type is Decimal:
                if not isinstance(value, str):
                    raise ValueError("Expected decimal text.")
                value = Decimal(value)
                if not value.is_finite() or value < 0 or value.as_tuple().exponent < -2:
                    raise ValueError("Invalid stored monetary amount.")
            elif type(value) is not field.type:
                raise ValueError(f"Incorrect value type for {field.name}.")
            values[field.name] = value
        return cls(**values)


@dataclass(frozen=True)
class Owner(Record):
    id: str
    name: str
    contact: str
    email: str
    address: str


@dataclass(frozen=True)
class Pet(Record):
    id: str
    owner_id: str
    name: str
    species: str
    breed: str
    birth_date: str
    gender: str
    identification: str

    def age(self, today):
        from datetime import date
        birth = date.fromisoformat(self.birth_date)
        return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


@dataclass(frozen=True)
class Veterinarian(Record):
    id: str
    name: str
    specialization: str
    contact: str
    days: str
    start: str
    end: str


@dataclass(frozen=True)
class Appointment(Record):
    id: str
    pet_id: str
    vet_id: str
    date: str
    time: str
    duration: int
    category: str
    status: str


@dataclass(frozen=True)
class Visit(Record):
    id: str
    appointment_id: str
    date: str
    notes: str
    service: str
    follow_up: str


@dataclass(frozen=True)
class Vaccination(Record):
    id: str
    pet_id: str
    vaccine: str
    administered: str
    due: str


@dataclass(frozen=True)
class Bill(Record):
    id: str
    appointment_id: str
    category: str
    base: Decimal
    fees: Decimal
    discount: Decimal
    total: Decimal
    date: str
    status: str


@dataclass(frozen=True)
class Payment(Record):
    id: str
    bill_id: str
    date: str
    amount: Decimal
    method: str
    reference: str


@dataclass(frozen=True)
class ServiceCategory(Record):
    name: str
    price: Decimal
    active: bool
