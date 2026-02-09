from django.contrib import admin

from .models import Unit, UnitImage, UnitType


@admin.register(UnitType)
class UnitTypeAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar")
	search_fields = ("name_en", "name_ar")


class UnitImageInline(admin.TabularInline):
	model = UnitImage
	extra = 1


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
	list_display = (
		"id",
		"title_en",
		"developer",
		"project",
		"unit_type",
		"status",
		"is_active",
		"created_at",
	)
	list_filter = (
		"status",
		"is_active",
		"unit_type",
		"developer",
		"project",
		"has_offer",
		"is_resale",
	)
	search_fields = ("title_en", "title_ar")
	raw_id_fields = ("developer", "project", "created_by", "approved_by")
	filter_horizontal = ("features",)
	inlines = [UnitImageInline]
	list_select_related = ("developer", "project", "unit_type", "created_by", "approved_by")


@admin.register(UnitImage)
class UnitImageAdmin(admin.ModelAdmin):
	list_display = ("id", "unit", "created_at")
	list_select_related = ("unit",)
