from django.urls import path

from .views import DashboardCustomerEventsView

urlpatterns = [
    path("customers/events/", DashboardCustomerEventsView.as_view(), name="dashboard_customer_events"),
]
