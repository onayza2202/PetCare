from decimal import Decimal
from tests import ClinicCase
from services.billing_service import BillingService


class BillingTests(ClinicCase):
    def setUp(self):
        super().setUp()
        self.billing = BillingService(self.db)
        self.item = self.complete()

    def test_bill_formula_price_snapshot_and_duplicate(self):
        bill = self.billing.bill(self.item.id, "23.455", "3.00")
        self.assertEqual(bill.total, Decimal("520.46"))
        self.billing.category("General Consultation", "600", "price")
        self.assertEqual(self.billing.find(bill.id)[0].base, Decimal("500.00"))
        with self.assertRaisesRegex(ValueError, "already has a bill"):
            self.billing.bill(self.item.id)

    def test_discount_and_fee_validation(self):
        for fees, discount in (("0", "501"), ("-1", "0"), ("0", "-1")):
            with self.subTest(fees=fees, discount=discount), self.assertRaises(ValueError):
                self.billing.bill(self.item.id, fees, discount)

    def test_partial_then_full_payment(self):
        bill = self.billing.bill(self.item.id)
        self.billing.pay(bill.id, "100", "UPI")
        self.assertEqual(self.billing.find(bill.id)[0].status, "Partially Paid")
        self.assertEqual(self.billing.balance(bill), Decimal("400.00"))
        self.billing.pay(bill.id, "400", "Card")
        self.assertEqual(self.billing.find(bill.id)[0].status, "Paid")

    def test_overpayment_rejected(self):
        bill = self.billing.bill(self.item.id)
        with self.assertRaises(ValueError):
            self.billing.pay(bill.id, "501", "Cash")
        self.assertEqual(self.billing.payments(bill.id), [])

    def test_deactivation_preserves_history_and_blocks_booking(self):
        self.billing.category("General Consultation", action="deactivate")
        with self.assertRaisesRegex(ValueError, "active"):
            self.book()
        self.assertEqual(self.billing.bill(self.item.id).base, Decimal("500.00"))
