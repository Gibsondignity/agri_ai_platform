from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
	class Roles(models.TextChoices):
		FARMER = "farmer", "Farmer"
		BUYER = "buyer", "Buyer"
		ADMIN = "administrator", "Administrator"

	class VerificationStatus(models.TextChoices):
		PENDING = "pending", "Pending"
		APPROVED = "approved", "Approved"
		REJECTED = "rejected", "Rejected"

	role = models.CharField(max_length=20, choices=Roles.choices, default=Roles.BUYER)
	verification_status = models.CharField(
		max_length=20,
		choices=VerificationStatus.choices,
		default=VerificationStatus.PENDING,
	)
	phone_number = models.CharField(max_length=20, blank=True)
	location = models.CharField(max_length=120, blank=True)

	@property
	def is_farmer(self):
		return self.role == self.Roles.FARMER

	@property
	def is_buyer(self):
		return self.role == self.Roles.BUYER

	@property
	def full_name(self):
		name = f"{self.first_name} {self.last_name}".strip()
		return name or self.username

	@property
	def is_approved(self):
		return self.verification_status == self.VerificationStatus.APPROVED
