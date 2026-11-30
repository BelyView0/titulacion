import threading

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DispositivoPush, Notificacion
from .push import enviar_push_notificacion


@receiver(post_save, sender=Notificacion)
def push_al_crear_notificacion(sender, instance, created, **kwargs):
    if not created or not getattr(settings, 'PUSH_HABILITADO', True):
        return

    def lanzar():
        # Solo los alumnos con la app registran dispositivos.
        if DispositivoPush.objects.filter(
                usuario_id=instance.destinatario_id, activo=True).exists():
            threading.Thread(
                target=enviar_push_notificacion,
                args=(instance.pk,), daemon=True,
            ).start()

    transaction.on_commit(lanzar)