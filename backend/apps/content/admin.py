from django.contrib import admin

from apps.content.models import Comment, Post, Video


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "likes", "reports", "deleted", "is_blog", "created_at")
    list_filter = ("deleted", "is_blog")
    search_fields = ("id", "author__username")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "post", "likes", "deleted", "created_at")
    list_filter = ("deleted",)


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "views", "likes", "is_published", "is_nsfw", "is_deleted", "created_at")
    list_filter = ("is_published", "is_nsfw", "is_deleted")
