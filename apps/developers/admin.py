from django.contrib import admin

from .models import Developer


@admin.register(Developer)
class DeveloperAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar", "website_url", "user", "created_at")
	list_filter = ("created_at",)
	search_fields = ("name_en", "name_ar", "website_url")
	raw_id_fields = ("user",)
