"""Django URLs: админка и HTML-страницы (экран согласия OAuth 2.0)."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("oauth/", include("apps.oauth.urls")),
]
