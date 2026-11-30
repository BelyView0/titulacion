from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DispositivoPush, Notificacion
from .push import enviar_push_notificacion

# Un solo grupo de hilos, acotado, en lugar de un hilo nuevo por aviso.
# Cada hilo abre su propia conexión a PostgreSQL: con un aviso masivo
# (p. ej. 300 alumnos) un hilo por aviso podía agotar max_connections.
# Con el grupo, el exceso espera en cola. Los hilos se crean al primer envío
# (no al importar), así que es seguro con gunicorn.
_EJECUTOR_PUSH = ThreadPoolExecutor(
    max_workers=getattr(settings, 'PUSH_MAX_HILOS', 4),
    thread_name_prefix='push',
)


@receiver(post_save, sender=Notificacion)
def push_al_crear_notificacion(sender, instance, created, **kwargs):
    if not created or not getattr(settings, 'PUSH_HABILITADO', True):
        return

    def lanzar():
        # Solo los alumnos con la app registran dispositivos.
        if DispositivoPush.objects.filter(
                usuario_id=instance.destinatario_id, activo=True).exists():
            _EJECUTOR_PUSH.submit(enviar_push_notificacion, instance.pk)

    transaction.on_commit(lanzar)