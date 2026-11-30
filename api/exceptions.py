"""
Formato único de error para toda la API móvil.

Cualquier respuesta de error trae SIEMPRE:

    {"detail": "Mensaje legible para mostrar al usuario"}

y, cuando el error es de validación de campos, además:

    {"detail": "...", "errors": {"campo": "Mensaje del campo", ...}}

`errors` solo trae el primer mensaje de cada campo (texto, no lista), para que
la app pueda pintarlo directo bajo el input. Si el error viene de un token
(401) se conserva además `code` (p. ej. "token_not_valid").

Las vistas que arman su propio Response de error deben seguir la misma forma
(ver `error_campo`).
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

MENSAJE_GENERICO = 'No se pudo completar la solicitud.'


def _primer_mensaje(valor):
    """Reduce listas/dicts anidados de DRF al primer mensaje de texto."""
    if isinstance(valor, (list, tuple)):
        for elemento in valor:
            mensaje = _primer_mensaje(elemento)
            if mensaje:
                return mensaje
        return ''

    if isinstance(valor, dict):
        for elemento in valor.values():
            mensaje = _primer_mensaje(elemento)
            if mensaje:
                return mensaje
        return ''

    return str(valor) if valor is not None else ''


def error_campo(campo, mensaje, codigo=status.HTTP_400_BAD_REQUEST):
    """Response de error de un campo, con la forma estándar de la API."""
    return Response(
        {'detail': mensaje, 'errors': {campo: mensaje}},
        status=codigo,
    )


def exception_handler_api(exc, context):
    response = exception_handler(exc, context)

    if response is None:
        return None

    datos = response.data

    # Lista suelta (ValidationError(['...'])) -> solo mensaje general.
    if isinstance(datos, (list, tuple)):
        response.data = {'detail': _primer_mensaje(datos) or MENSAJE_GENERICO}
        return response

    if not isinstance(datos, dict):
        response.data = {'detail': _primer_mensaje(datos) or MENSAJE_GENERICO}
        return response

    # Errores de autenticación / permisos / throttling: ya traen `detail`.
    if 'detail' in datos and not _es_error_de_campos(response):
        nuevo = {'detail': _primer_mensaje(datos['detail']) or MENSAJE_GENERICO}

        if 'code' in datos:
            nuevo['code'] = datos['code']

        response.data = nuevo
        return response

    # Errores de validación: {campo: [mensajes]}.
    errores = {}
    general = ''

    for campo, valor in datos.items():
        mensaje = _primer_mensaje(valor)

        if not mensaje:
            continue

        if campo in ('non_field_errors', 'detail'):
            general = general or mensaje
        else:
            errores[campo] = mensaje

    detail = general or next(iter(errores.values()), MENSAJE_GENERICO)

    response.data = {'detail': detail}

    if errores:
        response.data['errors'] = errores

    return response


def _es_error_de_campos(response):
    """Un 400 con más claves que `detail` es de validación de campos."""
    return response.status_code == status.HTTP_400_BAD_REQUEST and any(
        clave != 'detail' for clave in response.data
    )
