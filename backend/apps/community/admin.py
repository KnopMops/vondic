from django.contrib import admin

from apps.community.models import Channel, Group


@admin.register(Channel)
class ChannelAdmin(admin.ModelAdmin):
    list_display = ("id", "owner", "type", "invite_code", "require_approval", "created_at")
    list_filter = ("type", "require_approval")


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("id", "owner", "invite_code", "require_approval", "created_at")
    list_filter = ("require_approval",)
