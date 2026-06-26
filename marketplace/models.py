from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import models
from PIL import Image, ImageOps


class ProductCategory(models.Model):
	name = models.CharField(max_length=120, unique=True)
	slug = models.SlugField(max_length=140, unique=True)
	description = models.TextField(blank=True)
	is_active = models.BooleanField(default=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["name"]

	def __str__(self):
		return self.name


class ProduceListing(models.Model):
	class Category(models.TextChoices):
		CEREALS = "cereals", "Cereals"
		VEGETABLES = "vegetables", "Vegetables"
		FRUITS = "fruits", "Fruits"
		LEGUMES = "legumes", "Legumes"
		TUBERS = "tubers", "Tubers"
		LIVESTOCK = "livestock", "Livestock"
		OTHER = "other", "Other"

	class ListingStatus(models.TextChoices):
		AVAILABLE = "available", "Available"
		SOLD = "sold", "Sold"
		UNAVAILABLE = "unavailable", "Unavailable"

	farmer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings")
	title = models.CharField(max_length=200)
	category = models.CharField(max_length=20, choices=Category.choices)
	description = models.TextField()
	quantity_available = models.DecimalField(max_digits=10, decimal_places=2)
	unit = models.CharField(max_length=30, default="kg")
	price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
	location = models.CharField(max_length=160)
	availability_date = models.DateField(null=True, blank=True)
	feature_requested = models.BooleanField(default=False)
	is_featured = models.BooleanField(default=False)
	featured_at = models.DateTimeField(null=True, blank=True)
	status = models.CharField(max_length=20, choices=ListingStatus.choices, default=ListingStatus.AVAILABLE)
	is_active = models.BooleanField(default=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ["-created_at"]

	def __str__(self):
		return f"{self.title} - {self.farmer.username}"

	@property
	def cover_image(self):
		images = list(self.images.all())
		if not images:
			return None
		for image in images:
			if image.is_cover:
				return image
		return images[0]


class ProductImage(models.Model):
	MAX_IMAGE_SIZE = (1800, 1800)
	THUMBNAIL_SIZE = (480, 480)

	listing = models.ForeignKey(ProduceListing, on_delete=models.CASCADE, related_name="images")
	image = models.ImageField(upload_to="products/gallery/")
	thumbnail = models.ImageField(upload_to="products/gallery/thumbs/", blank=True)
	caption = models.CharField(max_length=180, blank=True)
	display_order = models.PositiveSmallIntegerField(default=0)
	is_cover = models.BooleanField(default=False)
	uploaded_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["display_order", "uploaded_at"]

	def __str__(self):
		return f"{self.listing.title} image {self.pk}"

	def _to_rgb(self, image):
		if image.mode == "RGBA":
			background = Image.new("RGB", image.size, (255, 255, 255))
			background.paste(image, mask=image.split()[3])
			return background
		if image.mode not in ("RGB", "L"):
			return image.convert("RGB")
		if image.mode == "L":
			return image.convert("RGB")
		return image

	def _render_jpeg(self, image, size):
		processed = ImageOps.exif_transpose(image)
		processed = self._to_rgb(processed)
		processed.thumbnail(size, Image.Resampling.LANCZOS)
		buffer = BytesIO()
		processed.save(buffer, format="JPEG", quality=84, optimize=True)
		return ContentFile(buffer.getvalue())

	def _render_thumbnail(self, image):
		processed = ImageOps.exif_transpose(image)
		processed = self._to_rgb(processed)
		processed = ImageOps.fit(processed, self.THUMBNAIL_SIZE, method=Image.Resampling.LANCZOS)
		buffer = BytesIO()
		processed.save(buffer, format="JPEG", quality=78, optimize=True)
		return ContentFile(buffer.getvalue())

	def _set_cover_defaults(self):
		if self.is_cover:
			self.listing.images.exclude(pk=self.pk).update(is_cover=False)
			return
		if not self.listing.images.exclude(pk=self.pk).filter(is_cover=True).exists():
			self.is_cover = True

	def save(self, *args, **kwargs):
		is_new = self._state.adding
		previous_image_name = None
		if not is_new and self.pk:
			previous_image_name = type(self).objects.filter(pk=self.pk).values_list("image", flat=True).first()

		if is_new and self.display_order == 0:
			max_order = self.listing.images.aggregate(models.Max("display_order")).get("display_order__max") or 0
			self.display_order = max_order + 1

		self._set_cover_defaults()
		super().save(*args, **kwargs)

		should_process_image = self.image and (
			is_new or previous_image_name != self.image.name or not self.thumbnail
		)
		if should_process_image:
			with Image.open(self.image) as source_image:
				base_name = self.image.name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
				self.image.save(f"{base_name}.jpg", self._render_jpeg(source_image, self.MAX_IMAGE_SIZE), save=False)
				self.thumbnail.save(
					f"{base_name}_thumb.jpg",
					self._render_thumbnail(source_image),
					save=False,
				)
			super().save(update_fields=["image", "thumbnail"])

		if self.is_cover:
			self.listing.images.exclude(pk=self.pk).filter(is_cover=True).update(is_cover=False)

	def delete(self, *args, **kwargs):
		listing = self.listing
		was_cover = self.is_cover
		super().delete(*args, **kwargs)
		if was_cover:
			next_cover = listing.images.order_by("display_order", "uploaded_at").first()
			if next_cover and not next_cover.is_cover:
				next_cover.is_cover = True
				next_cover.save(update_fields=["is_cover"])


class ProductView(models.Model):
	buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="viewed_products")
	listing = models.ForeignKey(ProduceListing, on_delete=models.CASCADE, related_name="views")
	last_viewed_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ["-last_viewed_at"]
		unique_together = ("buyer", "listing")

	def __str__(self):
		return f"{self.buyer.username} viewed {self.listing.title}"


class SavedProduct(models.Model):
	buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_products")
	listing = models.ForeignKey(ProduceListing, on_delete=models.CASCADE, related_name="saved_by")
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-created_at"]
		unique_together = ("buyer", "listing")

	def __str__(self):
		return f"{self.buyer.username} saved {self.listing.title}"
