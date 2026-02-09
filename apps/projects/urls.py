from django.urls import path

from .views import (
    ProjectListCreateView,
    ProjectRestoreView,
    ProjectRetrieveUpdateDestroyView,
    ProjectReviewView,
)

urlpatterns = [
    path("projects/", ProjectListCreateView.as_view(), name="project-list-create"),
    path("projects/<int:pk>/", ProjectRetrieveUpdateDestroyView.as_view(), name="project-detail"),
    path("projects/<int:pk>/review/", ProjectReviewView.as_view(), name="project-review"),
    path("projects/<int:pk>/restore/", ProjectRestoreView.as_view(), name="project-restore"),
]
