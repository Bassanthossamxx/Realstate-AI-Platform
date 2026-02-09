from django.urls import path

from .views import (
    CustomerInquiryListCreateView,
    CustomerInquiryContactUpdateView,
    FavoriteListCreateView,
    FavoriteDestroyView,
    CompareProjectsView,
    CompareUnitsView,
)

urlpatterns = [
    path('inqury/', CustomerInquiryListCreateView.as_view(), name='customer_inqury'),
    path('inqury/<int:pk>/contacted/', CustomerInquiryContactUpdateView.as_view(), name='customer_inqury_contacted'),
    path('favorites/', FavoriteListCreateView.as_view(), name='customer_favorites'),
    path('favorites/<int:pk>/', FavoriteDestroyView.as_view(), name='customer_favorite_delete'),
    path('compare/projects/', CompareProjectsView.as_view(), name='customer_compare_projects'),
    path('compare/units/', CompareUnitsView.as_view(), name='customer_compare_units'),
]
