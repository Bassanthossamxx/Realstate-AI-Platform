from django.contrib import admin

from .models import Project, ProjectImage


class ProjectImageInline(admin.TabularInline):
	model = ProjectImage
	extra = 1


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
	list_display = (
		"id",
		"title_en",
		"developer",
		"country",
		"city",
		"status",
		"appear_on_home_page",
		"is_active",
		"created_at",
	)
	list_filter = (
		"status",
		"appear_on_home_page",
		"is_active",
		"country",
		"city",
		"developer",
	)
	search_fields = ("title_en", "title_ar", "location_text")
	raw_id_fields = ("developer", "country", "city", "created_by")
	filter_horizontal = ("features",)
	inlines = [ProjectImageInline]
	list_select_related = ("developer", "country", "city", "created_by")


@admin.register(ProjectImage)
class ProjectImageAdmin(admin.ModelAdmin):
	list_display = ("id", "project", "created_at")
	list_select_related = ("project",)
