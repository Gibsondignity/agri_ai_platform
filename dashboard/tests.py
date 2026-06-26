from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from inquiries.models import Inquiry
from marketplace.models import ProduceListing, ProductCategory
from marketplace import views as marketplace_views
from pricing.models import PriceData, PriceSuggestion


class DemoReadinessFlowTests(TestCase):
	password = "DemoPass123!"

	def setUp(self):
		self._original_sync_listing_images = marketplace_views._sync_listing_images
		marketplace_views._sync_listing_images = lambda form, listing, request: True

		self.admin_user = User.objects.create_superuser(
			username="admin_demo",
			email="admin@example.com",
			password=self.password,
			role=User.Roles.ADMIN,
			verification_status=User.VerificationStatus.APPROVED,
		)
		self.approved_farmer = User.objects.create_user(
			username="starter_farmer",
			email="starter_farmer@example.com",
			password=self.password,
			first_name="Starter",
			last_name="Farmer",
			role=User.Roles.FARMER,
			verification_status=User.VerificationStatus.APPROVED,
		)
		self.category = ProductCategory.objects.create(
			name="Vegetables",
			slug="vegetables",
			description="Fresh vegetables",
			is_active=True,
		)
		self.public_listing = ProduceListing.objects.create(
			farmer=self.approved_farmer,
			title="Starter Tomatoes",
			category=ProduceListing.Category.VEGETABLES,
			description="Starter public listing for anonymous browsing.",
			quantity_available=100,
			unit="crate",
			price_per_unit=64.50,
			location="Kumasi",
			availability_date=timezone.localdate(),
			status=ProduceListing.ListingStatus.AVAILABLE,
			is_active=True,
		)
		self.base_price_record = PriceData.objects.create(
			product_name="Tomato",
			category="Vegetables",
			market_location="Kumasi Central",
			minimum_price=58.00,
			maximum_price=72.00,
			average_price=65.00,
			date_recorded=timezone.localdate(),
		)

	def tearDown(self):
		marketplace_views._sync_listing_images = self._original_sync_listing_images

	def test_public_marketplace_supports_homepage_browse_search_and_filter_without_login(self):
		home_response = self.client.get(reverse("core:home"))
		self.assertEqual(home_response.status_code, 200)
		self.assertContains(home_response, "Connect Farmers to Verified Buyers")
		self.assertContains(home_response, self.public_listing.title)

		list_response = self.client.get(reverse("marketplace:listings"))
		self.assertEqual(list_response.status_code, 200)
		self.assertContains(list_response, self.public_listing.title)

		filtered_response = self.client.get(
			reverse("marketplace:listings"),
			{"q": "Tomatoes", "category": ProduceListing.Category.VEGETABLES, "location": "Kumasi"},
		)
		self.assertEqual(filtered_response.status_code, 200)
		self.assertContains(filtered_response, self.public_listing.title)

		detail_response = self.client.get(reverse("marketplace:listing_detail", args=[self.public_listing.pk]))
		self.assertEqual(detail_response.status_code, 200)
		self.assertContains(detail_response, self.public_listing.title)

	def test_end_to_end_demo_workflow_and_admin_management(self):
		farmer_signup_response = self.client.post(
			reverse("accounts:signup"),
			{
				"first_name": "Kwame",
				"last_name": "Agyei",
				"username": "kwame_farmer",
				"email": "kwame_farmer@example.com",
				"phone_number": "+233240000001",
				"location": "Techiman",
				"role": User.Roles.FARMER,
				"password1": self.password,
				"password2": self.password,
			},
		)
		self.assertEqual(farmer_signup_response.status_code, 302)
		farmer = User.objects.get(username="kwame_farmer")
		self.assertEqual(farmer.verification_status, User.VerificationStatus.PENDING)

		self.assertTrue(self.client.login(username="admin_demo", password=self.password))
		approve_farmer_response = self.client.post(
			reverse("accounts:update_verification_status", args=[farmer.pk, "approve"])
		)
		self.assertEqual(approve_farmer_response.status_code, 302)
		farmer.refresh_from_db()
		self.assertEqual(farmer.verification_status, User.VerificationStatus.APPROVED)

		users_page = self.client.get(reverse("dashboard:admin_manage_users"))
		self.assertEqual(users_page.status_code, 200)
		self.assertContains(users_page, "kwame_farmer")

		create_price_response = self.client.post(
			reverse("dashboard:admin_manage_price_data"),
			{
				"product_name": "Onion",
				"category": "Vegetables",
				"market_location": "Tamale Central",
				"minimum_price": "70.00",
				"maximum_price": "95.00",
				"average_price": "82.50",
				"date_recorded": timezone.localdate().isoformat(),
			},
		)
		self.assertEqual(create_price_response.status_code, 302)
		onion_price = PriceData.objects.get(product_name="Onion")

		edit_price_response = self.client.post(
			reverse("dashboard:admin_edit_price_data", args=[onion_price.pk]),
			{
				"product_name": "Onion",
				"category": "Vegetables",
				"market_location": "Tamale Central",
				"minimum_price": "72.00",
				"maximum_price": "96.00",
				"average_price": "84.00",
				"date_recorded": timezone.localdate().isoformat(),
			},
		)
		self.assertEqual(edit_price_response.status_code, 302)
		onion_price.refresh_from_db()
		self.assertEqual(float(onion_price.average_price), 84.0)

		create_category_response = self.client.post(
			reverse("dashboard:admin_manage_categories"),
			{
				"name": "Herbs",
				"slug": "herbs",
				"description": "Leafy herbs and spices",
				"is_active": "on",
			},
		)
		self.assertEqual(create_category_response.status_code, 302)
		herb_category = ProductCategory.objects.get(slug="herbs")

		edit_category_response = self.client.post(
			reverse("dashboard:admin_edit_category", args=[herb_category.pk]),
			{
				"name": "Fresh Herbs",
				"slug": "herbs",
				"description": "Leafy herbs and spices",
				"is_active": "on",
			},
		)
		self.assertEqual(edit_category_response.status_code, 302)
		herb_category.refresh_from_db()
		self.assertEqual(herb_category.name, "Fresh Herbs")
		self.client.logout()

		self.assertTrue(self.client.login(username="kwame_farmer", password=self.password))
		farmer_dashboard_response = self.client.get(reverse("dashboard:farmer_dashboard"))
		self.assertEqual(farmer_dashboard_response.status_code, 200)

		create_listing_response = self.client.post(
			reverse("marketplace:create_listing"),
			{
				"title": "Tomato Crates",
				"category": ProduceListing.Category.VEGETABLES,
				"description": "Freshly harvested tomato crates for urban buyers.",
				"quantity_available": "80",
				"unit": "crate",
				"price_per_unit": "67.50",
				"location": "Techiman",
				"availability_date": timezone.localdate().isoformat(),
				"status": ProduceListing.ListingStatus.AVAILABLE,
				"is_active": "on",
			},
		)
		self.assertEqual(create_listing_response.status_code, 302)
		listing = ProduceListing.objects.get(farmer=farmer, title="Tomato Crates")
		self.assertTrue(PriceSuggestion.objects.filter(product=listing).exists())

		edit_listing_response = self.client.post(
			reverse("marketplace:edit_listing", args=[listing.pk]),
			{
				"title": "Tomato Crates Premium",
				"category": ProduceListing.Category.VEGETABLES,
				"description": "Sorted tomato crates with premium grading.",
				"quantity_available": "75",
				"unit": "crate",
				"price_per_unit": "69.00",
				"location": "Techiman",
				"availability_date": timezone.localdate().isoformat(),
				"status": ProduceListing.ListingStatus.AVAILABLE,
				"is_active": "on",
			},
		)
		self.assertEqual(edit_listing_response.status_code, 302)
		listing.refresh_from_db()
		self.assertEqual(listing.title, "Tomato Crates Premium")

		temporary_listing_response = self.client.post(
			reverse("marketplace:create_listing"),
			{
				"title": "Temporary Okra",
				"category": ProduceListing.Category.VEGETABLES,
				"description": "Temporary listing for CRUD verification.",
				"quantity_available": "20",
				"unit": "bag",
				"price_per_unit": "40.00",
				"location": "Techiman",
				"availability_date": timezone.localdate().isoformat(),
				"status": ProduceListing.ListingStatus.AVAILABLE,
				"is_active": "on",
			},
		)
		self.assertEqual(temporary_listing_response.status_code, 302)
		temporary_listing = ProduceListing.objects.get(farmer=farmer, title="Temporary Okra")

		delete_listing_response = self.client.post(reverse("marketplace:delete_listing", args=[temporary_listing.pk]))
		self.assertEqual(delete_listing_response.status_code, 302)
		self.assertFalse(ProduceListing.objects.filter(pk=temporary_listing.pk).exists())
		self.client.logout()

		buyer_signup_response = self.client.post(
			reverse("accounts:signup"),
			{
				"first_name": "Abena",
				"last_name": "Mensima",
				"username": "abena_buyer",
				"email": "abena_buyer@example.com",
				"phone_number": "+233240000002",
				"location": "Accra",
				"role": User.Roles.BUYER,
				"password1": self.password,
				"password2": self.password,
			},
		)
		self.assertEqual(buyer_signup_response.status_code, 302)
		buyer = User.objects.get(username="abena_buyer")
		self.assertEqual(buyer.verification_status, User.VerificationStatus.PENDING)

		self.assertTrue(self.client.login(username="admin_demo", password=self.password))
		approve_buyer_response = self.client.post(
			reverse("accounts:update_verification_status", args=[buyer.pk, "approve"])
		)
		self.assertEqual(approve_buyer_response.status_code, 302)
		buyer.refresh_from_db()
		self.assertEqual(buyer.verification_status, User.VerificationStatus.APPROVED)

		manage_products_page = self.client.get(reverse("dashboard:admin_manage_products"))
		self.assertEqual(manage_products_page.status_code, 200)
		self.assertContains(manage_products_page, listing.title)

		reports_page = self.client.get(reverse("dashboard:admin_reports"))
		self.assertEqual(reports_page.status_code, 200)
		self.assertContains(reports_page, "Average Suggested Prices by Category")
		self.assertContains(reports_page, "Products With No Historical Data")

		delete_price_response = self.client.post(reverse("dashboard:admin_delete_price_data", args=[onion_price.pk]))
		self.assertEqual(delete_price_response.status_code, 302)
		self.assertFalse(PriceData.objects.filter(pk=onion_price.pk).exists())

		delete_category_response = self.client.post(reverse("dashboard:admin_delete_category", args=[herb_category.pk]))
		self.assertEqual(delete_category_response.status_code, 302)
		self.assertFalse(ProductCategory.objects.filter(pk=herb_category.pk).exists())
		self.client.logout()

		buyer_browse_response = self.client.get(reverse("marketplace:listings"))
		self.assertEqual(buyer_browse_response.status_code, 200)
		self.assertContains(buyer_browse_response, listing.title)

		self.assertTrue(self.client.login(username="abena_buyer", password=self.password))
		buyer_dashboard_response = self.client.get(reverse("dashboard:buyer_dashboard"))
		self.assertEqual(buyer_dashboard_response.status_code, 200)

		inquiry_response = self.client.post(
			reverse("inquiries:create_inquiry", args=[listing.pk]),
			{
				"message": "I need 30 crates for delivery this weekend.",
				"quantity_interested": "30",
				"preferred_contact_method": Inquiry.ContactMethod.WHATSAPP,
			},
		)
		self.assertEqual(inquiry_response.status_code, 302)
		inquiry = Inquiry.objects.get(buyer=buyer, listing=listing)
		self.assertEqual(inquiry.farmer, farmer)
		self.client.logout()

		self.assertTrue(self.client.login(username="kwame_farmer", password=self.password))
		farmer_inquiries_response = self.client.get(reverse("inquiries:my_inquiries"))
		self.assertEqual(farmer_inquiries_response.status_code, 200)
		self.assertContains(farmer_inquiries_response, "I need 30 crates for delivery this weekend.")
