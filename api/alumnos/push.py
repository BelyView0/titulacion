import re

from rest_framework.response import Response
from rest_framework.views import APIView

from alumnos.models import DispositivoPush
from .permissions import IsAlumno

TOKEN_RE = re.compile(r'^(Expo|Exponent)PushToken\[[^\]]+\]$')


class RegistrarPushAPIView(APIView):
    permission_classes = [IsAlumno]  # sin IsCorreoVerificado: se registra desde el inicio

    def post(self, request):
        token = str(request.data.get('token') or '').strip()
        plataforma = str(request.data.get('plataforma') or '').lower()

        if not TOKEN_RE.match(token):
            return Response(
                {
                    'detail': (
                        'Token de notificaciones inválido. Se requiere el '
                        'Expo push token (ExponentPushToken[...]), no el '
                        'token nativo de FCM/APNs.'
                    ),
                    'token': 'Formato de token inválido.',
                },
                status=400,
            )

        if plataforma not in ('android', 'ios'):
            return Response(
                {
                    'detail': 'Plataforma inválida. Usa "android" o "ios".',
                    'plataforma': 'Valor inválido.',
                },
                status=400,
            )

        # Si el token ya existía con otra cuenta (mismo teléfono), pasa a esta.
        DispositivoPush.objects.update_or_create(
            token=token,
            defaults={'usuario': request.user, 'plataforma': plataforma, 'activo': True},
        )
        return Response({'detail': 'Dispositivo registrado.'})


class BajaPushAPIView(APIView):
    permission_classes = [IsAlumno]

    def post(self, request):
        token = str(request.data.get('token') or '').strip()
        DispositivoPush.objects.filter(token=token, usuario=request.user).delete()
        return Response({'detail': 'Dispositivo dado de baja.'})