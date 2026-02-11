from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify

from apps.core.choices import AddedByRoles, ProjectStatus
from apps.core.models import City, Country, Feature
from apps.core.validation import (
	validate_arabic_text,
	validate_english_text,
	validate_image_webp_only,
	validate_image_is_webp,
	validate_lat_lng_json,
	validate_markdown_text,
)


class Project(models.Model):
	def _generate_unique_slug(self) -> str:
		base_slug = slugify(self.title_en)[:200] or "project"
		slug = base_slug
		counter = 1
		while Project.objects.filter(slug=slug).exclude(id=self.id).exists():
			slug = f"{base_slug}-{counter}"
			counter += 1
		return slug

	developer = models.ForeignKey(
		"developers.Developer",
		on_delete=models.CASCADE,
		related_name="projects",
	)
	country = models.ForeignKey(
		Country,
		on_delete=models.CASCADE,
		related_name="projects",
	)
	city = models.ForeignKey(
		City,
		on_delete=models.CASCADE,
		related_name="projects",
	)

	title_en = models.CharField(max_length=255, validators=[validate_english_text])
	title_ar = models.CharField(max_length=255, validators=[validate_arabic_text])
	badge_en = models.CharField(max_length=100, blank=True)
	badge_ar = models.CharField(max_length=100, blank=True)
	description_en = models.TextField(validators=[validate_markdown_text])
	description_ar = models.TextField(validators=[validate_markdown_text])
	location_text = models.CharField(max_length=255)
	slug = models.SlugField(max_length=255, unique=True, blank=True)

	starting_price = models.DecimalField(max_digits=12, decimal_places=2)

	cover_image = models.ImageField(
		upload_to="projects/covers/",
		validators=[validate_image_webp_only, validate_image_is_webp],
	)

	map_location = models.JSONField(
		blank=True,
		null=True,
		validators=[validate_lat_lng_json],
	)

	status = models.CharField(
		max_length=20,
		choices=ProjectStatus.choices,
		default=ProjectStatus.PENDING,
	)
	appear_on_home_page = models.BooleanField(default=False)
	is_active = models.BooleanField(default=True)

	links = models.JSONField(blank=True, null=True)
	meta = models.JSONField(blank=True, null=True)
	rejection_comment = models.TextField(blank=True, null=True)

	features = models.ManyToManyField(Feature, blank=True, related_name="projects")

	created_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		related_name="created_projects",
		blank=True,
		null=True,
	)
	approved_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		related_name="approved_projects",
		blank=True,
		null=True,
	)
	created_by_role = models.CharField(
		max_length=20,
		choices=AddedByRoles.choices,
	)
	approved_at = models.DateTimeField(blank=True, null=True)

	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ["-created_at"]

	def clean(self) -> None:
		super().clean()
		if self.country_id and self.city_id and self.city.country_id != self.country_id:
			raise ValidationError({"city": "City must belong to the selected country."})

	def save(self, *args, **kwargs):
		if not self.slug:
			self.slug = self._generate_unique_slug()
		super().save(*args, **kwargs)

	def __str__(self) -> str:
		return self.title_en


class ProjectImage(models.Model):
	project = models.ForeignKey(
		Project,
		on_delete=models.CASCADE,
		related_name="images",
	)
	image = models.ImageField(
		upload_to="projects/images/",
		validators=[validate_image_webp_only, validate_image_is_webp],
	)

	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["id"]

	def __str__(self) -> str:
		return f"ProjectImage {self.id} for {self.project_id}"
