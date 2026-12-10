from django.apps import AppConfig


class ContentConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Content'

    def ready(self):
        from Content.services.media_cleanup import register_media_cleanup
        register_media_cleanup()
