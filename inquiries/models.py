from django.conf import settings
from django.db import models


class Inquiry(models.Model):
	class Status(models.TextChoices):
		SENT = "sent", "Sent"
		RESPONDED = "responded", "Responded"
		CLOSED = "closed", "Closed"

	class ContactMethod(models.TextChoices):
		PHONE = "phone", "Phone Call"
		EMAIL = "email", "Email"
		WHATSAPP = "whatsapp", "WhatsApp"
		PLATFORM = "platform", "In-Platform Messaging"

	listing = models.ForeignKey("marketplace.ProduceListing", on_delete=models.CASCADE, related_name="inquiries")
	buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inquiries")
	farmer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_inquiries", null=True, blank=True)
	message = models.TextField()
	quantity_interested = models.DecimalField(max_digits=10, decimal_places=2, default=1)
	preferred_contact_method = models.CharField(max_length=20, choices=ContactMethod.choices, default=ContactMethod.PHONE)
	status = models.CharField(max_length=20, choices=Status.choices, default=Status.SENT)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ["-created_at"]

	def __str__(self):
		return f"Inquiry by {self.buyer.username} on {self.listing.title}"
