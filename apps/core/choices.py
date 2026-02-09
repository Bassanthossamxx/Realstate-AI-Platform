from django.db import models
from django.utils.translation import gettext_lazy as _


class AdAppearPlace(models.TextChoices):
    HOME = "home", "Home Page"
    PROJECTS = "projects", "Projects"
    UNITS = "units", "Units"
    OTHER = "other", "Other"

AD_APPEAR_PLACES = AdAppearPlace.choices

class UserRoles(models.TextChoices):
    CUSTOMER = 'customer', _('Customer')
    DEVELOPER = 'developer', _('Developer')
    CONTENT_CREATOR = 'content_creator', _('Content Creator')
    STAFF = 'staff', _('Staff')
    MANAGER = 'manager', _('Manager')
    SUPERUSER = 'superuser', _('Superuser')

class ProjectStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class UnitStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class PurchaseType(models.TextChoices):
    DEVELOPER = "developer", "Developer"
    INDIVIDUAL = "individual", "Individual"


class InstallmentPlan(models.TextChoices):
    MONTHLY = "monthly", "Monthly"
    QUARTERLY = "quarterly", "Quarterly"
    HALF_YEAR = "half_year", "Half Year"
    YEARLY = "yearly", "Yearly"


class FinishingStatus(models.TextChoices):
    FINISHED = "finished", "Finished"
    STILL = "still", "Still"


class DeliveryType(models.TextChoices):
    LUXURY = "luxury", "Luxury"
    SUPER_LUXURY = "super_luxury", "Super Luxury"


class AddedByRoles(models.TextChoices):
    MANAGER = "manager", "Manager"
    STAFF = "staff", "Staff"
    DEVELOPER = "developer", "Developer"


class EventType(models.TextChoices):
    PROJECT_VIEW = "project_view", "Project View"
    UNIT_VIEW = "unit_view", "Unit View"
    SEARCH = "search", "Search"
    FAVORITE_ADD = "favorite_add", "Favorite Add"
    FAVORITE_REMOVE = "favorite_remove", "Favorite Remove"
    INQUIRY = "inquiry", "Inquiry"
    COMPARE = "compare", "Compare"
    CLICK = "click", "Click"


class EntityType(models.TextChoices):
    PROJECT = "project", "Project"
    UNIT = "unit", "Unit"
    SEARCH = "search", "Search"
    NONE = "none", "None"
