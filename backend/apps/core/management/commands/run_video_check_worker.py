"""Django management command: воркер RabbitMQ для модерации видео (video_check_queue)."""
from __future__ import annotations

import json
import logging
import time

import pika
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.content.models import Video

logger = logging.getLogger("video_check_worker")


class Command(BaseCommand):
    help = "Запускает RabbitMQ-воркер проверки загруженных видео (video_check_queue)."

    def handle(self, *args, **options):
        url = settings.RABBITMQ_URL
        self.stdout.write(self.style.SUCCESS(f"Starting video_check_worker ({url})..."))
        while True:
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                ch.queue_declare(queue="video_check_queue", durable=True)
                ch.basic_qos(prefetch_count=1)

                def on_msg(channel, method, properties, body):
                    try:
                        payload = json.loads(body)
                        video_id = payload.get("video_id")
                        if video_id:
                            video = Video.objects.filter(id=video_id).first()
                            if video:
                                logger.info("Checking video %s", video.id)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    except Exception as exc:
                        logger.error("video_check error: %s", exc)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    finally:
                        close_old_connections()

                ch.basic_consume(queue="video_check_queue", on_message_callback=on_msg)
                ch.start_consuming()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                logger.warning("RabbitMQ lost (%s), reconnecting in 5s...", exc)
                time.sleep(5)
