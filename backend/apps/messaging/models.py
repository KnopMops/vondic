"""Модель сообщений Vondic (`messages`) с прозрачным шифрованием контента."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.accounts.models import VondicUser
from apps.community.models import Channel, Group
from apps.core.crypto import EncryptedTextField
from apps.core.fields import SafeJSONField


class Message(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    content = EncryptedTextField()
    attachments = SafeJSONField(null=True, blank=True)
    type = models.TextField(default="text")
    sender = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="sender_id", related_name="sent_messages")
    target = models.ForeignKey(
        VondicUser, on_delete=models.SET_NULL, null=True, blank=True, db_column="target_id", related_name="received_messages"
    )
    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True, db_column="group_id", related_name="messages")
    channel = models.ForeignKey(
        Channel, on_delete=models.CASCADE, null=True, blank=True, db_column="channel_id", related_name="messages"
    )
    is_deleted = models.BooleanField(default=False)
    is_edited = models.BooleanField(default=False)
    edit_history = SafeJSONField(null=True, blank=True)
    pinned_by = models.TextField(null=True, blank=True)
    reactions = SafeJSONField(null=True, blank=True)
    read_by = SafeJSONField(null=True, blank=True)
    reply_to_id = models.TextField(null=True, blank=True)
    forwarded_from_id = models.TextField(null=True, blank=True)
    thread_id = models.TextField(null=True, blank=True)
    disappear_after = models.IntegerField(null=True, blank=True)
    disappear_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "messages"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Сообщение"
        verbose_name_plural = "Сообщения"


class Poll(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    message_id = models.TextField(null=True, blank=True)
    question = models.TextField()
    options = SafeJSONField(default=list)
    is_anonymous = models.BooleanField(default=True)
    multiple_choice = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "polls"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Опрос"
        verbose_name_plural = "Опросы"


class PollVote(models.Model):
    id = models.AutoField(primary_key=True)
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, db_column="poll_id", related_name="votes")
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id")
    option_id = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "poll_votes"
        managed = settings.VONDIC_MANAGED_TABLES


class ChatFolder(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="chat_folders")
    name = models.TextField()
    icon = models.TextField(null=True, blank=True, default="📁")
    position = models.IntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "chat_folders"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Папка чатов"
        verbose_name_plural = "Папки чатов"


class ChatFolderItem(models.Model):
    id = models.AutoField(primary_key=True)
    folder = models.ForeignKey(ChatFolder, on_delete=models.CASCADE, db_column="folder_id", related_name="items")
    chat_type = models.TextField()
    chat_id = models.TextField()

    class Meta:
        db_table = "chat_folder_items"
        managed = settings.VONDIC_MANAGED_TABLES


class ScheduledMessage(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    sender = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="sender_id")
    target_user_id = models.TextField(null=True, blank=True)
    channel_id = models.TextField(null=True, blank=True)
    group_id = models.TextField(null=True, blank=True)
    content = models.TextField()
    type = models.TextField(default="text")
    attachments = SafeJSONField(null=True, blank=True)
    scheduled_at = models.DateTimeField()
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "scheduled_messages"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Отложенное сообщение"
        verbose_name_plural = "Отложенные сообщения"


class Mailbox(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.OneToOneField(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="mailbox")
    address = models.TextField(unique=True)
    display_name = models.TextField(null=True, blank=True)
    quota_mb = models.IntegerField(default=1024)
    is_active = models.IntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "mailboxes"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Почтовый ящик"
        verbose_name_plural = "Почтовые ящики"


class MailboxCredential(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    mailbox = models.OneToOneField(Mailbox, on_delete=models.CASCADE, db_column="mailbox_id", related_name="credential")
    password_encrypted = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "mailbox_credentials"
        managed = settings.VONDIC_MANAGED_TABLES
