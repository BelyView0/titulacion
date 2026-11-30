import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from alumnos.models import TicketPush
from alumnos.push import URL_RECIBOS, desactivar, post_expo

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Revisa recibos de push (>15 min) y desactiva dispositivos inválidos.'

    def handle(self, *args, **options):
        ahora = timezone.now()
        TicketPush.objects.filter(creado__lt=ahora - timedelta(hours=24)).delete()

        pendientes = list(
            TicketPush.objects.select_related('dispositivo')
            .filter(creado__lt=ahora - timedelta(minutes=15))[:1000]
        )
        if not pendientes:
            return

        r = post_expo(URL_RECIBOS, {'ids': [t.ticket_id for t in pendientes]})
        if r is None or r.status_code != 200:
            self.stderr.write('No se pudieron consultar los recibos.')
            return

        recibos = r.json().get('data', {})
        for t in pendientes:
            recibo = recibos.get(t.ticket_id)
            if recibo is None:
                continue
            if recibo.get('status') == 'error':
                error = (recibo.get('details') or {}).get('error')
                logger.warning('Recibo con error %s: %s', error, recibo.get('message'))
                if error == 'DeviceNotRegistered':
                    desactivar(t.dispositivo)
            t.delete()