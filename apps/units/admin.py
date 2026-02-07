from django.contrib import admin

from .models import UnitType


@admin.register(UnitType)
class UnitTypeAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar")
	search_fields = ("name_en", "name_ar")
