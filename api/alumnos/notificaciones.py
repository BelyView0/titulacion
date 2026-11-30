"""
Notificaciones del alumno para la app móvil (SIGET).

Replica lo que hace la campana de la web (templates/base.html):

  GET /api/v1/alumnos/notificaciones/
      Equivale a NotificacionesApiView (administracion/views.py).
      Devuelve las últimas notificaciones del usuario (limit=40, máximo 80).
      Por defecto NO las marca como leídas: listar no debe tener efectos
      secundarios. Con marcar_leidas=1 las marca al abrir el panel, como la
      campana de la web; `unread` es el total ANTES de marcarlas y llega en 0
      cuando se marcaron. Cada notificación trae `destino` (pantalla de la app).

  POST /api/v1/alumnos/notificaciones/marcar-leidas/
      Marca como leídas las notificaciones indicadas en `ids` (lista) o, sin
      `ids`, todas las del usuario. Responde con `marcadas` y `unread`.

  GET /api/v1/alumnos/notificaciones/resumen/
      Equivale a CheckRealTimeUpdatesView: consulta ligera con el número
      de notificaciones no leídas. La web la repite cada 8 segundos.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from administracion.models import ConfiguracionInstitucional
from alumnos.models import Notificacion
from alumnos.destinos import destino_app
from expediente.notifications import marcar_notificaciones_leidas

from .paginacion import paginacion_desde_query
from .permissions import IsAlumno, IsCorreoVerificado

LIMITE_POR_DEFECTO = 40
LIMITE_MAXIMO = 80
VALORES_VERDADEROS = ('1', 'true', 'si', 'sí')

# Igual que la web: este mensaje es una guía larga que solo se lee completa
# en el detalle, así que el panel muestra un resumen.
PREFIJO_DGP = 'DGP_INSTRUCCIONES'
RESUMEN_DGP = (
    'Instrucciones del proceso DGP / cédula. '
    'Abre el detalle para ver los pasos.'
)


def serializar_notificacion(n):
    """Mismos campos que el JSON del panel de la web."""
    mensaje = n.mensaje or ''

    if mensaje.startswith(PREFIJO_DGP):
        mensaje = RESUMEN_DGP

    return {
        'id': n.id,
        'titulo': n.titulo,
        'mensaje': mensaje,
        'tipo': n.tipo,
        'tipo_display': n.get_tipo_display(),
        'color': n.get_tipo_color(),
        'icono': n.get_tipo_icono(),
        'leida': n.leida,
        # ISO 8601, igual que el resto de la API (la app da el formato).
        'fecha': n.fecha,
        'url': n.url_relacionada or '',
        # Pantalla de la app a la que lleva la notificación (la `url` es una
        # ruta de la web y la app no debe interpretarla).
        'destino': destino_app(n.url_relacionada),
    }


class NotificacionesAlumnoAPIView(APIView):
    """Panel de notificaciones (campana)."""

    permission_classes = [IsAlumno, IsCorreoVerificado]

    def get(self, request):
        marcar = request.query_params.get(
            'marcar_leidas', '0'
        ).strip().lower() in VALORES_VERDADEROS

        limite, desplazamiento = paginacion_desde_query(
            request,
            limite_defecto=LIMITE_POR_DEFECTO,
            limite_maximo=LIMITE_MAXIMO,
        )

        consulta = Notificacion.objects.filter(
            destinatario=request.user
        ).order_by('-fecha')

        no_leidas = consulta.filter(leida=False).count()
        total = consulta.count()

        # Se serializa ANTES de marcar para que la app pueda resaltar
        # las que eran nuevas (igual que la web).
        items = [
            serializar_notificacion(n)
            for n in consulta[desplazamiento:desplazamiento + limite]
        ]

        if marcar and no_leidas:
            marcar_notificaciones_leidas(request.user)
            no_leidas = 0

        return Response({
            'unread': no_leidas,
            'notificaciones': items,
            'total': total,
            'limit': limite,
            'offset': desplazamiento,
            'hay_mas': desplazamiento + limite < total,
        })


class NotificacionesResumenAPIView(APIView):
    """Conteo ligero de no leídas para el polling de la app."""

    permission_classes = [IsAlumno, IsCorreoVerificado]

    def get(self, request):
        configuracion = ConfiguracionInstitucional.objects.first()

        return Response({
            'unread': Notificacion.objects.filter(
                destinatario=request.user,
                leida=False,
            ).count(),
            'global_timestamp': (
                configuracion.ultima_actualizacion if configuracion else 0.0
            ),
        })


class NotificacionesMarcarLeidasAPIView(APIView):
    """Marca notificaciones como leídas: las de `ids` o, sin `ids`, todas."""

    permission_classes = [IsAlumno, IsCorreoVerificado]

    def post(self, request):
        consulta = Notificacion.objects.filter(
            destinatario=request.user,
            leida=False,
        )

        ids = request.data.get('ids')

        if ids is not None:
            if not isinstance(ids, list):
                return Response(
                    {'detail': 'El campo ids debe ser una lista de números.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                ids = [int(i) for i in ids]
            except (TypeError, ValueError):
                return Response(
                    {'detail': 'El campo ids debe ser una lista de números.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            consulta = consulta.filter(pk__in=ids)

        marcadas = consulta.update(leida=True)

        return Response({
            'marcadas': marcadas,
            'unread': Notificacion.objects.filter(
                destinatario=request.user,
                leida=False,
            ).count(),
        })
