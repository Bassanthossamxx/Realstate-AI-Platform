from django.contrib import admin

from .models import Ad, Article, City, Country, Feature, Slider, StoredMedia


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar", "appear_on_home_page", "created_at")
	list_filter = ("appear_on_home_page",)
	search_fields = ("name_en", "name_ar")


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar", "country", "appear_on_home_page", "created_at")
	list_filter = ("appear_on_home_page", "country")
	search_fields = ("name_en", "name_ar")
	list_select_related = ("country",)


@admin.register(Slider)
class SliderAdmin(admin.ModelAdmin):
	list_display = ("id", "index", "appear_on_home_page", "created_at")
	list_filter = ("appear_on_home_page",)
	ordering = ("index", "id")


@admin.register(Ad)
class AdAdmin(admin.ModelAdmin):
	list_display = ("id", "appear_place", "created_at")
	list_filter = ("appear_place",)


@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
	list_display = ("id", "name_en", "name_ar")
	search_fields = ("name_en", "name_ar")


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
	list_display = ("id", "title_en", "title_ar", "created_at", "updated_at")
	search_fields = ("title_en", "title_ar")
	ordering = ("-created_at",)


@admin.register(StoredMedia)
class StoredMediaAdmin(admin.ModelAdmin):
	list_display = ("id", "name", "content_type", "size", "created_at")
	search_fields = ("name", "original_name", "content_type")
	ordering = ("-created_at",)
