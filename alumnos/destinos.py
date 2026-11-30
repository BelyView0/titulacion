"""
Traduce las URLs de la web (las que guarda Notificacion.url_relacionada) a
pantallas de la app móvil.

Las notificaciones se crean con rutas de la web (p. ej. /alumno/expediente/).
La app no debe interpretar esas rutas: recibe un `destino` con el nombre de la
pantalla a abrir y, si hace falta, parámetros. Lo usan la API de notificaciones
y el push, de modo que tocar una notificación lleve siempre a la misma pantalla.

Pantallas que puede devolver (la app debe tener una para cada una):

    INICIO, EXPEDIENTE, SEGUIMIENTO, NOTIFICACIONES, PERFIL

Si la URL está vacía, no se reconoce o es de otro rol, el destino es
NOTIFICACIONES: la app siempre tiene dónde aterrizar.
"""
from urllib.parse import urlparse

from django.urls import Resolver404, resolve

PANTALLA_POR_DEFECTO = 'NOTIFICACIONES'

# nombre de vista (namespace:nombre) -> pantalla de la app
PANTALLAS = {
    'alumnos:dashboard': 'INICIO',
    'alumnos:expediente': 'EXPEDIENTE',
    'alumnos:expediente_crear': 'EXPEDIENTE',
    'alumnos:expediente_editar': 'EXPEDIENTE',
    'alumnos:solicitar_revision': 'EXPEDIENTE',
    'alumnos:enviar_documentos': 'EXPEDIENTE',
    'alumnos:confirmar_cita': 'EXPEDIENTE',
    'alumnos:reprogramar_cita': 'EXPEDIENTE',
    'alumnos:subir_pago': 'EXPEDIENTE',
    'alumnos:descargar_preficha': 'EXPEDIENTE',
    'alumnos:documento_cargar': 'EXPEDIENTE',
    'alumnos:confirmar_asistencia': 'EXPEDIENTE',
    'alumnos:descargar_oficio_jurado': 'EXPEDIENTE',
    'alumnos:descargar_documentos_protocolo': 'EXPEDIENTE',
    'alumnos:subir_acta_exencion': 'EXPEDIENTE',
    'alumnos:timeline': 'SEGUIMIENTO',
    'alumnos:notificaciones': 'NOTIFICACIONES',
    'perfil': 'PERFIL',
}


def destino_app(url):
    """
    Devuelve {'pantalla': str, 'params': dict} para una URL de la web.

    `params` lleva `documento_id` cuando la URL apunta a un documento
    concreto; en los demás casos va vacío.
    """
    destino = {'pantalla': PANTALLA_POR_DEFECTO, 'params': {}}

    ruta = urlparse(url or '').path
    if not ruta:
        return destino

    try:
        coincidencia = resolve(ruta)
    except Resolver404:
        return destino

    pantalla = PANTALLAS.get(coincidencia.view_name)
    if pantalla is None:
        return destino

    destino['pantalla'] = pantalla

    if coincidencia.view_name == 'alumnos:documento_cargar':
        destino['params']['documento_id'] = coincidencia.kwargs.get('pk')

    return destino