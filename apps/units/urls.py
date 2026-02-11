from django.urls import path

from .views import (
    UnitListCreateView,
    UnitPublicRetrieveView,
    UnitRecommendationView,
    UnitResaleListView,
    UnitRestoreView,
    UnitReviewView,
    UnitSpecialOffersView,
    UnitRetrieveUpdateDestroyView,
    UnitTypeListCreateView,
    UnitTypeRetrieveUpdateDestroyView,
)

urlpatterns = [
    path('unit/types/', UnitTypeListCreateView.as_view(), name='unit-type-list-create'),
    path('unit/types/<int:pk>/', UnitTypeRetrieveUpdateDestroyView.as_view(), name='unit-type-detail'),
    path('units/', UnitListCreateView.as_view(), name='unit-list-create'),
    path('projects/<slug:project_slug>/units/<int:unit_id>/', UnitPublicRetrieveView.as_view(), name='unit-detail-public'),
    path('units/<int:pk>/', UnitRetrieveUpdateDestroyView.as_view(), name='unit-detail'),
    path('units/<int:pk>/review/', UnitReviewView.as_view(), name='unit-review'),
    path('units/<int:pk>/restore/', UnitRestoreView.as_view(), name='unit-restore'),
    path('units/offers/', UnitSpecialOffersView.as_view(), name='unit-offers'),
    path('units/resale/', UnitResaleListView.as_view(), name='unit-resale'),
    path('units/recommendation/', UnitRecommendationView.as_view(), name='unit-recommendation'),
]
