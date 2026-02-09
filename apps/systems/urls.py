from django.urls import path

from .views import GlobalSearchView, GlobalSearchHistoryView

urlpatterns = [
    path("search/", GlobalSearchView.as_view(), name="global_search"),
    path("search/history/", GlobalSearchHistoryView.as_view(), name="global_search_history"),
]
