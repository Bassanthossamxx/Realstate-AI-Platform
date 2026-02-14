from django.urls import path

from .views import DashboardCustomerChatHistoryView, DashboardCustomerEventsView

urlpatterns = [
    path("customers/events/", DashboardCustomerEventsView.as_view(), name="dashboard_customer_events"),
    path(
        "customers/chat-history/",
        DashboardCustomerChatHistoryView.as_view(),
        name="dashboard_customer_chat_history",
    ),
]
