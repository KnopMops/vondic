from django.contrib import admin

from apps.accounts.models import Device, Friendship, UserSession, VondicUser


@admin.register(VondicUser)
class VondicUserAdmin(admin.ModelAdmin):
    list_display = ("username", "email", "role", "is_verified", "is_blocked", "premium", "created_at")
    search_fields = ("username", "email", "id")
    list_filter = ("role", "is_verified", "is_blocked", "premium")


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "device_type", "device_name", "ip_address", "last_active", "expires_at")
    search_fields = ("user__username", "ip_address", "device_name")
    list_filter = ("device_type",)


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "platform", "device_type", "updated_at")
    search_fields = ("user__username", "token")
    list_filter = ("platform", "device_type")


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ("id", "requester", "addressee", "status", "updated_at")
    search_fields = ("requester__username", "addressee__username")
    list_filter = ("status",)
