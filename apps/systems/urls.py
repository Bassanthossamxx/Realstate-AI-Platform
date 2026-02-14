from django.urls import path
from .views import GlobalSearchView, GlobalSearchHistoryView,ChatbotView, DashboardChatSessionView

urlpatterns = [
    path("search/", GlobalSearchView.as_view(), name="global_search"),
    path("search/history/", GlobalSearchHistoryView.as_view(), name="global_search_history"),
    path("chat/", ChatbotView.as_view(), name="chatbot"),
    path("dashboard/chat/<int:session_id>/", DashboardChatSessionView.as_view(), name="dashboard-chat"),
]