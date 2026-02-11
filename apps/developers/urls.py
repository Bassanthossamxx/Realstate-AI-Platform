from django.urls import path

from .views import (
    DeveloperListCreateView,
    DeveloperPublicRetrieveView,
    DeveloperRetrieveUpdateDestroyView,
)

urlpatterns = [
    path('developers/', DeveloperListCreateView.as_view(), name='developer-list-create'),
    path('developers/<slug:slug>/', DeveloperPublicRetrieveView.as_view(), name='developer-detail-public'),
    path('developers/<int:pk>/', DeveloperRetrieveUpdateDestroyView.as_view(), name='developer-detail'),
]
