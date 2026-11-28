from django.contrib import admin

from apps.oauth.models import OAuthClient


@admin.register(OAuthClient)
class OAuthClientAdmin(admin.ModelAdmin):
    list_display = ("name", "client_id", "user", "is_active", "verified", "created_at")
    search_fields = ("name", "client_id", "user__username")
    list_filter = ("is_active", "verified")
