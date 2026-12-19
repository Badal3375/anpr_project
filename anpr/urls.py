from django.urls import path

from . import views

app_name = "anpr"

urlpatterns = [
    path("", views.index, name="index"),
    path("history/", views.history, name="history"),
    path("history/export.csv", views.export_csv, name="export"),
    path("records/<int:pk>/", views.record_detail, name="detail"),
    path("records/<int:pk>/delete/", views.record_delete, name="delete"),
    path("watchlist/", views.watchlist, name="watchlist"),
    path("watchlist/<int:pk>/toggle/", views.watchlist_toggle, name="watchlist_toggle"),
    path("watchlist/<int:pk>/delete/", views.watchlist_delete, name="watchlist_delete"),
    path("api/recognize/", views.api_recognize, name="api_recognize"),
]
