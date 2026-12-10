from functools import lru_cache

from django.apps import apps
from django.db import models, transaction
from django.db.models.signals import post_delete, post_save, pre_save


@lru_cache(maxsize=1)
def file_fields():
    return {model: [field for field in model._meta.fields if isinstance(field, models.FileField)]
            for model in apps.get_app_config("Content").get_models()}


def remove_if_unused(field, name, using):
    for model, fields in file_fields().items():
        for other in fields:
            if other.storage == field.storage and model.objects.using(using).filter(**{other.name: name}).exists():
                return
    field.storage.delete(name)


def remember_replaced(sender, instance, raw, using, update_fields, **kwargs):
    if raw or instance._state.adding:
        return
    fields = [field.name for field in file_fields()[sender] if update_fields is None or field.name in update_fields]
    instance._previous_media = sender.objects.using(using).filter(pk=instance.pk).values(*fields).first() if fields else {}


def after_save(sender, instance, using, raw, **kwargs):
    if raw:
        return
    previous = instance.__dict__.pop("_previous_media", None) or {}
    for field in file_fields()[sender]:
        name = previous.get(field.name)
        if name and name != getattr(instance, field.name).name:
            transaction.on_commit(lambda f=field, n=name: remove_if_unused(f, n, using), using=using, robust=True)


def after_delete(sender, instance, using, **kwargs):
    for field in file_fields()[sender]:
        name = getattr(instance, field.name).name
        if name:
            transaction.on_commit(lambda f=field, n=name: remove_if_unused(f, n, using), using=using, robust=True)


def register_media_cleanup():
    for model, fields in file_fields().items():
        if fields:
            pre_save.connect(remember_replaced, sender=model)
            post_save.connect(after_save, sender=model)
            post_delete.connect(after_delete, sender=model)
