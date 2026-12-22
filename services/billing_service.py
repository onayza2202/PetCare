from dataclasses import replace
from datetime import date
from decimal import Decimal

from config import METHODS
from models import Bill, Payment, ServiceCategory
from utils import table
from validators import existing, money, required, unique

ZERO = Decimal("0.00")


class BillingService:
    def __init__(self, storage, today=date.today):
        self.storage = storage
        self.today = today

    def category(self, name, price=None, action="add"):
        name = required(name)
        categories = {item.name.casefold(): item for item in self.storage.all("services")}
        key = name.casefold()
        if action == "add":
            unique(key, categories)
            record = ServiceCategory(name, money(price), True)
        else:
            if key not in categories:
                raise ValueError("Service category was not found.")
            old = categories[key]
            if action == "deactivate":
                record = replace(old, active=False)
            elif action == "price":
                record = replace(old, price=money(price))
            else:
                raise ValueError("Unknown service category operation.")
        categories[key] = record
        self.storage.commit(services=list(categories.values()))
        return record

    def bill(self, appointment_id, fees="0", discount="0"):
        appointment = existing(appointment_id, self.storage.all("appointments"), "Appointment")
        if appointment.status != "Completed":
            raise ValueError("Billing requires a completed appointment.")
        if any(item.appointment_id == appointment.id for item in self.storage.all("bills")):
            raise ValueError("This appointment already has a bill.")
        base = next(item.price for item in self.storage.all("services") if item.name == appointment.category)
        fees, discount = money(fees), money(discount)
        total = base + fees - discount
        if total < ZERO:
            raise ValueError("Discount cannot exceed base charge plus fees.")
        bill = Bill(self.storage.next_id("bills"), appointment.id, appointment.category, base,
                    fees, discount, total, self.today().isoformat(), "Paid" if not total else "Unpaid")
        return self.storage.put("bills", bill)

    def payments(self, bill_id):
        return [item for item in self.storage.all("payments") if item.bill_id == bill_id]

    def balance(self, bill):
        return bill.total - sum((item.amount for item in self.payments(bill.id)), ZERO)

    def pay(self, bill_id, amount, method, reference=""):
        bills = self.storage.all("bills")
        bill = existing(bill_id, bills, "Bill")
        amount = money(amount)
        method = next((item for item in METHODS if item.casefold() == method.strip().casefold()), None)
        if method is None:
            raise ValueError("Use Cash, UPI, Card or Bank Transfer.")
        balance = self.balance(bill)
        if not ZERO < amount <= balance:
            raise ValueError(f"Payment must be positive and no more than INR {balance:.2f}.")
        payment = Payment(self.storage.next_id("payments"), bill.id, self.today().isoformat(),
                          amount, method, reference.strip())
        status = "Paid" if amount == balance else "Partially Paid"
        self.storage.commit(payments=[*self.storage.all("payments"), payment],
                            bills=[replace(item, status=status) if item == bill else item for item in bills])
        return payment

    def find(self, query="", status=""):
        pets = {item.id: item.pet_id for item in self.storage.all("appointments")}
        query = query.strip().casefold()
        return [item for item in self.storage.all("bills")
                if (not status or item.status.casefold() == status.strip().casefold())
                and any(query in value.casefold() for value in (item.id, item.appointment_id, pets[item.appointment_id]))]

    def invoice(self, bill_id):
        bill = existing(bill_id, self.storage.all("bills"), "Bill")
        appointment = existing(bill.appointment_id, self.storage.all("appointments"), "Appointment")
        pet = existing(appointment.pet_id, self.storage.all("pets"), "Pet")
        owner = existing(pet.owner_id, self.storage.all("owners"), "Owner")
        balance = self.balance(bill)
        amounts = [("Base charge", bill.base), ("Additional fees", bill.fees),
                   ("Discount", bill.discount), ("Final amount", bill.total),
                   ("Received", bill.total - balance), ("Outstanding", balance)]
        return (f"PETCARE INVOICE {bill.id}\nDate {bill.date} | {bill.status}\n"
                f"Appointment {appointment.id} | {bill.category}\n"
                f"Pet {pet.name} ({pet.id}) | Owner {owner.name}\n\n"
                + table(("Description", "INR"), [(label, f"{value:.2f}") for label, value in amounts])
                + "\n\nPayments\n"
                + table(("ID", "Date", "Method", "INR", "Reference"),
                        [(item.id, item.date, item.method, item.amount, item.reference)
                         for item in self.payments(bill.id)]))
