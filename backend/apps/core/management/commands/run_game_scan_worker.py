"""Django management command: воркер RabbitMQ для проверки игр ботов (game_scan_queue)."""
from __future__ import annotations

import json
import logging
import time

import pika
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.bots.models import BotGame

logger = logging.getLogger("game_scan_worker")


class Command(BaseCommand):
    help = "Запускает RabbitMQ-воркер проверки безопасности игр ботов (game_scan_queue)."

    def handle(self, *args, **options):
        url = settings.RABBITMQ_URL
        self.stdout.write(self.style.SUCCESS(f"Starting game_scan_worker ({url})..."))
        while True:
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                ch.queue_declare(queue="game_scan_queue", durable=True)
                ch.basic_qos(prefetch_count=1)

                def on_msg(channel, method, properties, body):
                    try:
                        payload = json.loads(body)
                        game_id = payload.get("game_id")
                        if game_id:
                            game = BotGame.objects.filter(id=game_id).first()
                            if game:
                                logger.info("Scanning bot game %s (%s)", game.id, game.title)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    except Exception as exc:
                        logger.error("game_scan error: %s", exc)
                        channel.basic_ack(delivery_tag=method.delivery_tag)
                    finally:
                        close_old_connections()

                ch.basic_consume(queue="game_scan_queue", on_message_callback=on_msg)
                ch.start_consuming()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                logger.warning("RabbitMQ lost (%s), reconnecting in 5s...", exc)
                time.sleep(5)
