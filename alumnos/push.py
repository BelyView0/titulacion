import logging
import time

import requests
from django.db import connection

from alumnos.destinos import destino_app
from alumnos.models import DispositivoPush, Notificacion, TicketPush

logger = logging.getLogger(__name__)

URL_ENVIO = 'https://exp.host/--/api/v2/push/send'
URL_RECIBOS = 'https://exp.host/--/api/v2/push/getReceipts'
PREFIJO_DGP = 'DGP_INSTRUCCIONES'
RESUMEN_DGP = 'Instrucciones del proceso DGP / cédula. Abre la app para ver los pasos.'
ESPERAS = (0, 2, 6)  # reintentos con espera creciente (429 y 5xx)


def post_expo(url, payload):
    ultimo = None
    for espera in ESPERAS:
        if espera:
            time.sleep(espera)
        try:
            r = requests.post(
                url, json=payload, timeout=10,
                headers={'Accept': 'application/json'},
            )
        except requests.RequestException as exc:
            ultimo = exc
            continue
        if r.status_code == 429 or r.status_code >= 500:
            ultimo = r.status_code
            continue
        return r
    logger.error('Expo Push no respondió: %s', ultimo)
    return None


def desactivar(dispositivo):
    dispositivo.activo = False
    dispositivo.save(update_fields=['activo', 'actualizado'])


def enviar_push_notificacion(notificacion_id):
    """Se ejecuta en un hilo aparte (ver signals.py)."""
    try:
        n = Notificacion.objects.filter(pk=notificacion_id).first()
        if n is None:
            return

        dispositivos = list(DispositivoPush.objects.filter(
            usuario_id=n.destinatario_id, activo=True))
        if not dispositivos:
            return

        no_leidas = Notificacion.objects.filter(
            destinatario_id=n.destinatario_id, leida=False).count()
        cuerpo = n.mensaje or ''
        if cuerpo.startswith(PREFIJO_DGP):
            cuerpo = RESUMEN_DGP

        destino = destino_app(n.url_relacionada)

        mensajes = [{
            'to': d.token,
            'title': n.titulo[:100],
            'body': cuerpo[:178],
            'sound': 'default',
            'badge': no_leidas,
            'priority': 'high',
            'data': {
                'notificacion_id': n.pk,
                'url': n.url_relacionada or '',
                'tipo': n.tipo,
                # Pantalla de la app a abrir al tocar el aviso (la `url` es
                # una ruta de la web).
                'destino': destino,
                'pantalla': destino['pantalla'],
            },
        } for d in dispositivos]

        r = post_expo(URL_ENVIO, mensajes)
        if r is None or r.status_code != 200:
            logger.error('Expo rechazó el envío: %s',
                         r.text[:300] if r is not None else 'sin respuesta')
            return

        for d, ticket in zip(dispositivos, r.json().get('data', [])):
            if ticket.get('status') == 'ok':
                TicketPush.objects.create(ticket_id=ticket['id'], dispositivo=d)
            elif (ticket.get('details') or {}).get('error') == 'DeviceNotRegistered':
                desactivar(d)
            else:
                logger.warning('Ticket con error: %s', ticket)
    except Exception:
        logger.exception('No se pudo enviar el push.')
    finally:
        connection.close()  # el hilo abrió su propia conexión