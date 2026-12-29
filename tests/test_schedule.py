"""Tests for pure-Python schedule projection and enrichment helpers."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "custom_components" / "modern_milkman"))
import schedule  # noqa: E402


class ScheduleTests(unittest.TestCase):
    def test_decode_available_days_bitmask(self) -> None:
        # Monday(1) + Wednesday(4) + Friday(16) = 21
        self.assertEqual(schedule.decode_available_days(21), ["Monday", "Wednesday", "Friday"])
        # Sunday = 64
        self.assertEqual(schedule.decode_available_days(64), ["Sunday"])
        self.assertEqual(schedule.decode_available_days(0), [])

    def test_day_to_bitmask(self) -> None:
        self.assertEqual(schedule.day_to_bitmask(1), 1)
        self.assertEqual(schedule.day_to_bitmask(64), 64)
        self.assertEqual(schedule.day_to_bitmask("Tuesday"), 2)
        self.assertEqual(schedule.day_to_bitmask("wed"), 4)
        self.assertIsNone(schedule.day_to_bitmask(True))
        self.assertIsNone(schedule.day_to_bitmask(99))

    def test_matches_cadence_fortnightly(self) -> None:
        anchor = "2026-12-01"  # Tuesday
        # Same week (week 0) matches
        self.assertTrue(schedule.matches_cadence(date(2026, 12, 1), 2, anchor))
        # Week +1 does not match fortnightly
        self.assertFalse(schedule.matches_cadence(date(2026, 12, 8), 2, anchor))
        # Week +2 matches
        self.assertTrue(schedule.matches_cadence(date(2026, 12, 15), 2, anchor))
        # Before anchor does not match
        self.assertFalse(schedule.matches_cadence(date(2026, 11, 24), 2, anchor))
        # Weekly always matches
        self.assertTrue(schedule.matches_cadence(date(2026, 12, 8), 1, anchor))

    def test_cutoff_parsing(self) -> None:
        now_before = datetime(2026, 12, 29, 18, 30)
        t, passed = schedule.parse_cutoff_details(
            {"cutOffDetails": {"cutOffTime": "20:00:00", "isPassedCutOff": False}},
            now=now_before,
        )
        self.assertEqual(t, "20:00")
        self.assertFalse(passed)

        t2, passed2 = schedule.parse_cutoff_details(None, fallback_time="20:00", now=datetime(2026, 12, 29, 20, 5))
        self.assertEqual(t2, "20:00")
        self.assertTrue(passed2)

    def test_build_snapshot_projections_full_pipeline(self) -> None:
        today = date(2026, 12, 28)  # Monday
        now = datetime(2026, 12, 28, 17, 0)
        snap = schedule.build_snapshot_projections(
            user_state={
                "customer": {
                    "user": {
                        "forename": "Alex",
                        "surname": "Doe",
                        "customerId": 42,
                        "hubId": 7,
                        "areaId": 3,
                        "availableDays": 1 | 4 | 16,  # Mon, Wed, Fri
                    }
                }
            },
            next_delivery={
                "deliveryDate": "2026-12-30T00:00:00Z",
                "items": [
                    {"productItemId": 101, "productName": "Whole Milk 1pt", "subscriptionItemId": 500, "quantity": 2},
                ],
            },
            subscriptions_payload={
                "subscriptionItems": [
                    {
                        "subscriptionItemId": 500,
                        "productItemId": 101,
                        "isOneTime": False,
                        "paused": False,
                        "state": 1,
                        "pauseDetails": [
                            {"fromDate": "2027-01-04", "toDate": "2027-01-06", "isDonated": True}
                        ],
                        "subscriptionItemSchedules": [
                            {"day": 1, "quantity": 1, "frequencyWeeks": 1},
                            {"day": 4, "quantity": 2, "frequencyWeeks": 1},
                        ],
                    },
                    {
                        "subscriptionItemId": 501,
                        "productItemId": 102,
                        "isOneTime": False,
                        "paused": False,
                        "state": "Cancelled",
                        "subscriptionItemSchedules": [
                            {"day": 16, "quantity": 1, "frequencyWeeks": 1},
                        ],
                    },
                ],
                "redeliveryItems": [],
            },
            moved_deliveries=[
                {"usualDate": "2027-01-01", "deliveryDate": "2027-01-02"},
                {"usualDate": "2027-01-11", "deliveryDate": "2027-01-12"},
            ],
            previous_deliveries=[
                {
                    "date": "2026-12-23",
                    "orderItems": [{"productItemId": 101, "quantity": 2}],
                }
            ],
            wastage={"bottlesSaved": 87, "wheelieBinsSaved": 2},
            cutoff_payload={"cutOffDetails": {"cutOffTime": "20:00", "isPassedCutOff": False}},
            product_titles_payload={"products": [{"productId": 101, "title": "Whole Milk 1pt"}]},
            product_prices_payload=[{"productId": 101, "price": 1.25}],
            balance_payload={"data": {"accountBalance": 3.5}},
            invoices_payload=[{"date": "2026-12-23"}],
            parcels_payload={"data": [{"collection_date": "2027-01-05"}]},
            today=today,
            now=now,
            horizon_weeks=3,
        )

        self.assertEqual(snap["account"]["name"], "Alex Doe")
        self.assertEqual(snap["account"]["available_days"], ["Monday", "Wednesday", "Friday"])
        self.assertEqual(snap["next_delivery_date"], "2026-12-30")
        self.assertEqual(snap["days_until_delivery"], 2)
        self.assertEqual(snap["next_basket_cost"], 2.5)
        self.assertEqual(snap["next_item_count"], 2)
        self.assertEqual(snap["bottles_saved"], 87)
        self.assertEqual(snap["account_balance"], 3.5)
        self.assertEqual(snap["active_subscription_count"], 1)  # cancelled excluded
        self.assertEqual(snap["paused_item_count"], 1)
        self.assertEqual(snap["last_delivery_date"], "2026-12-23")
        self.assertEqual(snap["next_parcel_date"], "2027-01-05")
        self.assertTrue(snap["moved_delivery_upcoming"])

        events_by_date = {ev["start_date"]: ev for ev in snap["calendar_events"]}
        self.assertEqual(events_by_date["2026-12-23"]["status"], "delivered")
        self.assertEqual(events_by_date["2026-12-30"]["status"], "scheduled")
        self.assertEqual(events_by_date["2026-12-30"]["total_cost"], 2.5)
        # Paused & donated range covers Jan 4 (Mon) and Jan 6 (Wed)
        self.assertEqual(events_by_date["2027-01-04"]["status"], "donated")
        self.assertEqual(events_by_date["2027-01-06"]["status"], "donated")
        # Moved Monday Jan 11 -> Tuesday Jan 12
        self.assertNotIn("2027-01-11", events_by_date)
        self.assertIn("2027-01-12", events_by_date)
        self.assertEqual(events_by_date["2027-01-12"]["moved_from"], "2027-01-11")
        self.assertEqual(events_by_date["2027-01-12"]["summary"], "Milkround (Moved)")

    def test_auth_and_categories_enrichment(self) -> None:
        snap = schedule.build_snapshot_projections(
            user_state={"customer": {"user": {"forename": "Alex", "surname": "Doe"}}},
            auth_payload={
                "user": {
                    "customerId": 99,
                    "hubId": 12,
                    "areaId": 4,
                    "availableDays": 1 | 4 | 16,
                }
            },
            next_delivery=None,
            subscriptions_payload={
                "subscriptionItems": [
                    {
                        "subscriptionItemId": 1,
                        "productItemId": 3978,
                        "isOneTime": False,
                        "paused": False,
                        "state": 1,
                        "subscriptionItemSchedules": [{"day": 4, "quantity": 2, "frequencyWeeks": 1}],
                    }
                ]
            },
            moved_deliveries=[],
            previous_deliveries=[],
            wastage={"bottlesSaved": 10},
            cutoff_payload=None,
            categories_payload={
                "categories": [
                    {
                        "products": [
                            {"productItemId": 3978, "title": "Whole Milk 1pt", "price": 1.35}
                        ]
                    }
                ]
            },
            today=date(2026, 12, 29),
            now=datetime(2026, 12, 29, 12, 0),
            horizon_weeks=2,
        )
        self.assertEqual(snap["account"]["customer_id"], 99)
        self.assertEqual(snap["account"]["hub_id"], 12)
        self.assertEqual(snap["account"]["available_days"], ["Monday", "Wednesday", "Friday"])
        self.assertEqual(snap["active_subscriptions"][0]["productName"], "Whole Milk 1pt")
        self.assertEqual(snap["active_subscriptions"][0]["unitPrice"], 1.35)
        self.assertEqual(snap["calendar_events"][0]["total_cost"], 2.7)

    def test_catalog_invoices_and_editability(self) -> None:
        today = date(2026, 12, 29)
        now = datetime(2026, 12, 29, 21, 0)  # after 20:00 cutoff
        snap = schedule.build_snapshot_projections(
            user_state={"customer": {"user": {"forename": "Alex", "surname": "Doe"}}},
            next_delivery={
                "deliveryDate": "2027-01-04",  # 6 days away -> still editable even after 20:00
                "items": [{"productItemId": 101, "productName": "Oat Drink", "quantity": 1}],
            },
            subscriptions_payload={"subscriptionItems": []},
            moved_deliveries=[],
            previous_deliveries=[],
            wastage={"bottlesSaved": 5},
            cutoff_payload={"cutOffDetails": {"cutOffTime": "20:00", "isPassedCutOff": True}},
            invoices_payload=[
                {"invoiceId": 1, "date": "2026-12-28", "amount": 5.50, "status": "paid"},
                {"invoiceId": 2, "date": "2026-12-10", "amount": 12.00, "status": "paid"},
                {"invoiceId": 3, "date": "2026-11-15", "amount": 9.00, "status": "paid"},
            ],
            categories_payload={
                "categories": [
                    {
                        "name": "Milk & Drinks",
                        "products": [
                            {
                                "productItemId": 101,
                                "title": "Oat Drink",
                                "price": 1.40,
                                "imageUrl": "https://cdn.example.com/oat.jpg",
                                "size": "1pt",
                            }
                        ],
                    }
                ]
            },
            today=today,
            now=now,
            horizon_weeks=2,
        )
        self.assertTrue(snap["is_passed_cutoff"])
        self.assertTrue(snap["next_delivery_editable"])
        self.assertEqual(snap["last_invoice_date"], "2026-12-28")
        self.assertEqual(snap["last_invoice_amount"], 5.5)
        self.assertEqual(snap["spend_last_7_days"], 5.5)
        self.assertEqual(snap["spend_last_30_days"], 17.5)
        self.assertEqual(snap["spend_this_month"], 17.5)
        self.assertEqual(snap["catalog_categories"], ["Milk & Drinks"])
        self.assertEqual(snap["product_catalog"][0]["imageUrl"], "https://cdn.example.com/oat.jpg")
        self.assertEqual(snap["next_items"][0]["imageUrl"], "https://cdn.example.com/oat.jpg")


if __name__ == "__main__":
    unittest.main()
