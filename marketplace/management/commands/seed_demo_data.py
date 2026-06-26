from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from inquiries.models import Inquiry
from marketplace.models import ProduceListing, ProductCategory
from pricing.models import PriceData
from pricing.services import generate_price_suggestion


class Command(BaseCommand):
	help = "Seed realistic demo data for farmers, buyers, products, categories, price records, and inquiries."
	default_password = "DemoPass123!"

	def handle(self, *args, **options):
		with transaction.atomic():
			self._create_admin_user()
			farmers = self._create_users()
			buyers = self._create_users(role="buyer")
			self._create_pending_users()
			self._create_categories()
			listings = self._create_listings(farmers)
			self._create_price_data()
			self._create_inquiries(buyers, listings)
			for listing in listings:
				generate_price_suggestion(listing)

		self.stdout.write(self.style.SUCCESS("Demo data seeded successfully."))
		self.stdout.write("Admin login: admin_demo / DemoPass123!")
		self.stdout.write("Approved demo farmer: kojo_farms / DemoPass123!")
		self.stdout.write("Approved demo buyer: market_hub / DemoPass123!")
		self.stdout.write("Pending demo farmer: pending_farmer / DemoPass123!")
		self.stdout.write("Pending demo buyer: pending_buyer / DemoPass123!")

	def _create_admin_user(self):
		admin_user, created = User.objects.get_or_create(
			username="admin_demo",
			defaults={
				"email": "admin.demo@example.com",
				"first_name": "System",
				"last_name": "Administrator",
				"role": User.Roles.ADMIN,
				"verification_status": User.VerificationStatus.APPROVED,
				"is_staff": True,
				"is_superuser": True,
				"is_active": True,
			},
		)
		needs_save = created
		if not admin_user.check_password(self.default_password):
			admin_user.set_password(self.default_password)
			needs_save = True
		if admin_user.role != User.Roles.ADMIN:
			admin_user.role = User.Roles.ADMIN
			needs_save = True
		if admin_user.verification_status != User.VerificationStatus.APPROVED:
			admin_user.verification_status = User.VerificationStatus.APPROVED
			needs_save = True
		if not admin_user.is_active:
			admin_user.is_active = True
			needs_save = True
		if not admin_user.is_staff:
			admin_user.is_staff = True
			needs_save = True
		if not admin_user.is_superuser:
			admin_user.is_superuser = True
			needs_save = True
		if needs_save:
			admin_user.save()

	def _create_users(self, role="farmer"):
		if role == "farmer":
			seed_users = [
				{
					"username": "kojo_farms",
					"first_name": "Kojo",
					"last_name": "Mensah",
					"email": "kojo.farms@example.com",
					"phone_number": "+233240111222",
					"location": "Kumasi",
				},
				{
					"username": "ama_harvest",
					"first_name": "Ama",
					"last_name": "Owusu",
					"email": "ama.harvest@example.com",
					"phone_number": "+233240333444",
					"location": "Tamale",
				},
			]
			verification_status = User.VerificationStatus.APPROVED
		else:
			seed_users = [
				{
					"username": "market_hub",
					"first_name": "Esi",
					"last_name": "Boateng",
					"email": "esi.buyer@example.com",
					"phone_number": "+233240555666",
					"location": "Accra",
				},
				{
					"username": "chef_nana",
					"first_name": "Nana",
					"last_name": "Adu",
					"email": "nana.chef@example.com",
					"phone_number": "+233240777888",
					"location": "Cape Coast",
				},
			]
			verification_status = User.VerificationStatus.APPROVED

		users = []
		for payload in seed_users:
			user, created = User.objects.get_or_create(username=payload["username"], defaults={**payload, "role": role})
			needs_save = created
			for field, value in payload.items():
				if getattr(user, field) != value:
					setattr(user, field, value)
					needs_save = True
			if user.role != role:
				user.role = role
				needs_save = True
			if user.verification_status != verification_status:
				user.verification_status = verification_status
				needs_save = True
			if not user.is_active:
				user.is_active = True
				needs_save = True
			if not user.check_password(self.default_password):
				user.set_password(self.default_password)
				needs_save = True
			if needs_save:
				user.save()
			users.append(user)
		return users

	def _create_pending_users(self):
		pending_users = [
			{
				"username": "pending_farmer",
				"first_name": "Yaw",
				"last_name": "Baffour",
				"email": "pending.farmer@example.com",
				"phone_number": "+233200101010",
				"location": "Sunyani",
				"role": User.Roles.FARMER,
			},
			{
				"username": "pending_buyer",
				"first_name": "Adwoa",
				"last_name": "Ansah",
				"email": "pending.buyer@example.com",
				"phone_number": "+233200202020",
				"location": "Takoradi",
				"role": User.Roles.BUYER,
			},
		]
		for payload in pending_users:
			user, created = User.objects.get_or_create(username=payload["username"], defaults=payload)
			needs_save = created
			for field, value in payload.items():
				if getattr(user, field) != value:
					setattr(user, field, value)
					needs_save = True
			if user.verification_status != User.VerificationStatus.PENDING:
				user.verification_status = User.VerificationStatus.PENDING
				needs_save = True
			if not user.is_active:
				user.is_active = True
				needs_save = True
			if not user.check_password(self.default_password):
				user.set_password(self.default_password)
				needs_save = True
			if needs_save:
				user.save()

	def _create_categories(self):
		categories = [
			("Cereals", "cereals"),
			("Vegetables", "vegetables"),
			("Fruits", "fruits"),
			("Tubers", "tubers"),
			("Legumes", "legumes"),
		]
		for name, slug in categories:
			ProductCategory.objects.get_or_create(
				slug=slug,
				defaults={"name": name, "description": f"Popular {name.lower()} trade category.", "is_active": True},
			)

	def _create_listings(self, farmers):
		listing_data = [
			(farmers[0], "Premium Maize", ProduceListing.Category.CEREALS, "Clean yellow maize from irrigated fields.", 480, "kg", 18.50, "Kumasi", 0),
			(farmers[0], "Fresh Tomatoes", ProduceListing.Category.VEGETABLES, "Firm tomatoes sorted for market traders.", 120, "crate", 65.00, "Kumasi", 1),
			(farmers[1], "Sweet Plantains", ProduceListing.Category.FRUITS, "Ripe plantains ready for wholesale buyers.", 350, "bunch", 22.00, "Tamale", 2),
			(farmers[1], "Yam Tubers", ProduceListing.Category.TUBERS, "Large ware yams with consistent sizing.", 200, "bag", 140.00, "Tamale", 3),
			(farmers[0], "Cowpea Beans", ProduceListing.Category.LEGUMES, "High-protein cowpea beans with low moisture.", 250, "bag", 95.00, "Ejisu", 4),
		]
		listings = []
		for farmer, title, category, description, qty, unit, price, location, offset in listing_data:
			listing, _ = ProduceListing.objects.get_or_create(
				farmer=farmer,
				title=title,
				defaults={
					"category": category,
					"description": description,
					"quantity_available": qty,
					"unit": unit,
					"price_per_unit": price,
					"location": location,
					"availability_date": timezone.localdate() - timedelta(days=offset * 2),
					"status": ProduceListing.ListingStatus.AVAILABLE,
					"is_active": True,
				},
			)
			listings.append(listing)
		return listings

	def _create_price_data(self):
		entries = [
			("Maize", "Cereals", "Kumasi Central", 17.00, 19.50, 18.20, 5),
			("Maize", "Cereals", "Accra Market", 18.00, 21.00, 19.40, 12),
			("Tomato", "Vegetables", "Tamale Central", 58.00, 68.00, 63.00, 3),
			("Tomato", "Vegetables", "Kumasi Central", 60.00, 71.00, 66.50, 9),
			("Plantain", "Fruits", "Cape Coast Market", 18.00, 24.00, 21.20, 15),
			("Yam", "Tubers", "Tamale Market", 130.00, 155.00, 142.00, 7),
			("Cowpea", "Legumes", "Ejisu Market", 90.00, 104.00, 96.50, 11),
		]
		for product_name, category, market_location, min_price, max_price, avg_price, days_ago in entries:
			PriceData.objects.get_or_create(
				product_name=product_name,
				category=category,
				market_location=market_location,
				date_recorded=timezone.localdate() - timedelta(days=days_ago),
				defaults={
					"minimum_price": min_price,
					"maximum_price": max_price,
					"average_price": avg_price,
				},
			)

	def _create_inquiries(self, buyers, listings):
		inquiries = [
			(buyers[0], listings[1], "Need 60 crates for a retail chain. Please confirm pickup terms.", 60, Inquiry.ContactMethod.WHATSAPP),
			(buyers[0], listings[2], "Requesting a sample order of plantains for restaurant supply.", 25, Inquiry.ContactMethod.PHONE),
			(buyers[1], listings[0], "Interested in weekly maize supply for poultry feed.", 200, Inquiry.ContactMethod.EMAIL),
		]
		for buyer, listing, message, quantity, method in inquiries:
			Inquiry.objects.get_or_create(
				buyer=buyer,
				listing=listing,
				defaults={
					"farmer": listing.farmer,
					"message": message,
					"quantity_interested": quantity,
					"preferred_contact_method": method,
					"status": Inquiry.Status.SENT,
				},
			)