from django.contrib import admin

from apps.platform.models import AppSetting, Escalation


@admin.register(AppSetting)
class AppSettingAdmin(admin.ModelAdmin):
    list_display = ("key",)
    search_fields = ("key",)


@admin.register(Escalation)
class EscalationAdmin(admin.ModelAdmin):
    list_display = ("id", "user_id", "status", "created_at", "answered_at")
    list_filter = ("status",)
    search_fields = ("user_id", "question")
