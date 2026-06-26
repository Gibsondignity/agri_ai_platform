from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from marketplace.models import ProduceListing
from pricing.models import PriceData
from pricing.services import get_price_intelligence_for_product


class PriceIntelligenceTests(TestCase):
	def setUp(self):
		self.password = "DemoPass123!"
		self.farmer = User.objects.create_user(
			username="intelligence_farmer",
			email="intelligence_farmer@example.com",
			password=self.password,
			role=User.Roles.FARMER,
			verification_status=User.VerificationStatus.APPROVED,
		)
		self.admin = User.objects.create_superuser(
			username="intelligence_admin",
			email="intelligence_admin@example.com",
			password=self.password,
			role=User.Roles.ADMIN,
			verification_status=User.VerificationStatus.APPROVED,
		)
		for offset, price in enumerate([120.0, 128.0, 133.0, 141.0, 137.0, 130.0]):
			PriceData.objects.create(
				product_name="Tomatoes",
				category="vegetables",
				market_location="Accra",
				minimum_price=round(price * 0.9, 2),
				maximum_price=round(price * 1.1, 2),
				average_price=price,
				date_recorded=timezone.localdate() - timezone.timedelta(days=offset * 8),
			)

	def test_ai_intelligence_computes_market_range_and_status(self):
		listing = ProduceListing.objects.create(
			farmer=self.farmer,
			title="Tomatoes",
			category=ProduceListing.Category.VEGETABLES,
			description="Fresh tomato crates",
			quantity_available=60,
			unit="crate",
			price_per_unit=132.00,
			location="Accra",
			status=ProduceListing.ListingStatus.AVAILABLE,
			is_active=True,
		)

		intelligence = get_price_intelligence_for_product(listing, persist=False)

		self.assertTrue(intelligence["has_data"])
		self.assertEqual(intelligence["records_used"], 6)
		self.assertGreaterEqual(intelligence["suggested_max_price"], intelligence["suggested_min_price"])
		self.assertEqual(intelligence["status"]["label"], "Within Market")
		self.assertIn("Based on", intelligence["explanation"])

	def test_ai_insights_page_shows_historical_records_and_metrics(self):
		listing = ProduceListing.objects.create(
			farmer=self.farmer,
			title="Tomatoes",
			category=ProduceListing.Category.VEGETABLES,
			description="Fresh tomato crates",
			quantity_available=60,
			unit="crate",
			price_per_unit=149.00,
			location="Accra",
			status=ProduceListing.ListingStatus.AVAILABLE,
			is_active=True,
		)
		self.client.login(username=self.admin.username, password=self.password)
		response = self.client.get(reverse("pricing:ai_insights", args=[listing.pk]))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "AI Price Intelligence Evidence")
		self.assertContains(response, "Historical Data Used for Calculation")
		self.assertContains(response, "Tomatoes")
