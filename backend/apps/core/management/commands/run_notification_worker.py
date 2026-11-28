"""Django management command: воркер RabbitMQ для email_queue и push_queue."""
from __future__ import annotations

import json
import logging
import os
import smtplib
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pika
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

logger = logging.getLogger("notification_worker")


def _send_smtp(to_email: str, subject: str, html: str) -> bool:
    host = os.environ.get("MAIL_SERVER", "localhost")
    port = int(os.environ.get("MAIL_PORT", "587"))
    sender = os.environ.get("MAIL_DEFAULT_SENDER", "noreply@vondic.ru")
    username = os.environ.get("MAIL_USERNAME")
    password = os.environ.get("MAIL_PASSWORD")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to_email
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            if os.environ.get("MAIL_USE_TLS", "True").lower() in ("true", "1", "yes"):
                server.starttls()
            if username and password:
                server.login(username, password)
            server.sendmail(sender, [to_email], msg.as_string())
        return True
    except Exception as exc:
        logger.error("SMTP error to %s: %s", to_email, exc)
        return False


class Command(BaseCommand):
    help = "Запускает RabbitMQ-воркер уведомлений (email_queue, push_queue) на Django ORM."

    def handle(self, *args, **options):
        url = settings.RABBITMQ_URL
        self.stdout.write(self.style.SUCCESS(f"Starting notification worker ({url})..."))

        while True:
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                ch.queue_declare(queue="email_queue", durable=True)
                ch.queue_declare(queue="push_queue", durable=True)
                ch.basic_qos(prefetch_count=10)

                def on_email(channel, method, properties, body):
                    try:
                        payload = json.loads(body)
                        to_email = payload.get("to_email")
                        if to_email and not _send_smtp(
                            to_email,
                            payload.get("subject", "Vondic Notification"),
                            payload.get("html", ""),
                        ):
                            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                            return
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    except Exception as exc:
                        logger.error("email_queue error: %s", exc)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    finally:
                        close_old_connections()

                def on_push(channel, method, properties, body):
                    try:
                        payload = json.loads(body)
                        logger.info("push_queue received type=%s user=%s", payload.get("type"), payload.get("user_id"))
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    except Exception as exc:
                        logger.error("push_queue error: %s", exc)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    finally:
                        close_old_connections()

                ch.basic_consume(queue="email_queue", on_message_callback=on_email)
                ch.basic_consume(queue="push_queue", on_message_callback=on_push)
                ch.start_consuming()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                logger.warning("RabbitMQ connection lost (%s), reconnecting in 5s...", exc)
                time.sleep(5)
