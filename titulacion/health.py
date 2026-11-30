"""Health check para el balanceador de AWS (ALB / ECS)."""
from django.db import connection
from django.http import HttpResponse, JsonResponse

RUTA = '/healthz/'


class HealthCheckMiddleware:
    """
    Responde GET /healthz/ antes de cualquier otro middleware.

    Va primero a propósito: el balanceador consulta por la IP interna del
    contenedor (Host distinto a tus dominios) y por http, así que no debe pasar
    por la validación de ALLOWED_HOSTS ni por la redirección a https.

    /healthz/        -> 200 si el proceso responde (no toca la base de datos).
    /healthz/?db=1   -> además hace SELECT 1; 503 si la base no responde.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == RUTA and request.method in ('GET', 'HEAD'):
            if request.GET.get('db'):
                try:
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT 1')
                        cursor.fetchone()
                except Exception:
                    return JsonResponse({'status': 'error', 'db': False}, status=503)

                return JsonResponse({'status': 'ok', 'db': True})

            return HttpResponse('ok', content_type='text/plain')

        return self.get_response(request)
