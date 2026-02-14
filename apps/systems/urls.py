from django.urls import path

from .chat_views import ChatbotView
from .views import GlobalSearchView, GlobalSearchHistoryView

urlpatterns = [
    path("search/", GlobalSearchView.as_view(), name="global_search"),
    path("search/history/", GlobalSearchHistoryView.as_view(), name="global_search_history"),
    path("chat/", ChatbotView.as_view(), name="chatbot"),
]
