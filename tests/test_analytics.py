from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest import TestCase

from services.analytics_service import AnalyticsService
from services.billing_service import BillingService
from storage import Storage
from tests import ClinicCase


class AnalyticsTests(ClinicCase):
    def test_revenue_and_percentages(self):
        completed = self.complete()
        other = self.book()
        self.appointments.status(other.id, "Cancelled")
        self.book("11:00")
        billing = BillingService(self.db)
        bill = billing.bill(completed.id)
        billing.pay(bill.id, "125", "Cash")
        data = AnalyticsService(self.db).calculate()
        self.assertEqual((data["billed"], data["collected"], data["outstanding"]),
                         (Decimal("500.00"), Decimal("125.00"), Decimal("375.00")))
        self.assertAlmostEqual(data["completion"], 100 / 3)
        self.assertAlmostEqual(data["cancellation"], 100 / 3)
        self.assertEqual(list(data["workload"].values()), [2])
        self.assertEqual(AnalyticsService(self.db).calculate(self.tomorrow)["appointments"], 2)

    def test_tied_rankings_include_both_vets(self):
        self.add_vet()
        data = AnalyticsService(self.db).calculate()
        self.assertEqual(len(data["highest"]), 2)
        self.assertEqual(data["highest"], data["lowest"])


class EmptyAnalyticsTests(TestCase):
    def test_empty_dashboard(self):
        with TemporaryDirectory() as directory:
            service = AnalyticsService(Storage(directory))
            data = service.calculate()
            self.assertEqual(data["completion"], 0)
            self.assertEqual(data["highest"], [])
            self.assertEqual(data["collected"], Decimal("0.00"))
            self.assertIn("PETCARE CLINIC ANALYTICS", service.dashboard(data))
