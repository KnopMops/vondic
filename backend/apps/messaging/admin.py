from django.contrib import admin

from apps.messaging.models import Message


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("id", "sender", "target", "group", "channel", "type", "is_edited", "is_deleted", "created_at")
    list_filter = ("type", "is_deleted", "is_edited")
