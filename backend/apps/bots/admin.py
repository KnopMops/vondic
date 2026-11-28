from django.contrib import admin

from apps.bots.models import Bot


@admin.register(Bot)
class BotAdmin(admin.ModelAdmin):
    list_display = ("name", "owner_id", "is_active", "is_verified", "created_at")
    search_fields = ("name", "owner_id", "id")
    list_filter = ("is_active", "is_verified")
