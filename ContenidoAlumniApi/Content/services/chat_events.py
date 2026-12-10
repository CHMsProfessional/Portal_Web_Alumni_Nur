from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction


def publish_after_commit(group, event):
    def publish():
        async_to_sync(get_channel_layer().group_send)(group, event)

    # La confirmación HTTP refleja el guardado incluso si Redis está reiniciándose.
    transaction.on_commit(publish, robust=True)
