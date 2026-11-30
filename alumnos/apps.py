from django.apps import AppConfig


class AlumnosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'alumnos'
    verbose_name = 'Alumnos'

    def ready(self):
        # Conecta los receivers (push al crear una Notificacion).
        from . import signals  # noqa: F401