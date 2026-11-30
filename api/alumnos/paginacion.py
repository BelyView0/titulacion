"""Paginación simple por `limit` y `offset` para las listas de la API de alumnos."""

LIMITE_HISTORIAL = 50
LIMITE_HISTORIAL_MAXIMO = 100


def _entero(valor, defecto):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return defecto


def paginacion_desde_query(request, limite_defecto, limite_maximo):
    """
    Lee `limit` y `offset` de la query string.

    `limit` queda entre 1 y `limite_maximo`; `offset` nunca es negativo.
    Valores inválidos o ausentes usan los predeterminados.
    """
    limite = _entero(request.query_params.get('limit'), limite_defecto)
    desplazamiento = _entero(request.query_params.get('offset'), 0)

    limite = max(1, min(limite, limite_maximo))
    desplazamiento = max(0, desplazamiento)

    return limite, desplazamiento
