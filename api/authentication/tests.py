"""
Pruebas de las reglas de cuenta que en la web aplican los middlewares y en
la API aplican los permisos (api/authentication/permissions.py).

Ejecutar:  python manage.py test api.authentication
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from administracion.models import PeriodoActividadUsuario, Usuario
from api.alumnos import urls as alumnos_urls
from api.alumnos.permissions import IsAlumno
from api.authentication.permissions import (
    MENSAJE_CAMBIO_PASSWORD,
    MENSAJE_PERIODO_INACTIVO,
)

# Endpoint de datos que solo exige IsAlumno (no necesita correo verificado).
URL_DATOS = '/api/v1/alumnos/push/baja/'
URL_LOGIN = '/api/v1/auth/login/'
PASSWORD = 'Clave-segura-123'

# Descargas con enlace firmado: no usan JWT a propósito.
SIN_PERMISOS_POR_DISENO = {
    'PrefichaPagoDescargaView',
    'DocumentosProtocoloDescargaView',
}


def crear_alumno(**extra):
    datos = {
        'username': '20990001',
        'password': PASSWORD,
        'rol': 'ALUMNO',
        'numero_control': '20990001',
        'debe_cambiar_password': False,
    }
    datos.update(extra)
    return Usuario.objects.create_user(**datos)


class EstadoDeCuentaEnApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hoy = timezone.localdate()

    def llamar(self, usuario):
        self.client.force_authenticate(user=usuario)
        return self.client.post(URL_DATOS, {'token': 'x'}, format='json')

    def test_alumno_normal_accede(self):
        self.assertEqual(self.llamar(crear_alumno()).status_code, 200)

    def test_sin_token_es_401(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.post(URL_DATOS, {}, format='json').status_code, 401
        )

    def test_cambio_de_password_pendiente_bloquea(self):
        r = self.llamar(crear_alumno(debe_cambiar_password=True))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['detail'], MENSAJE_CAMBIO_PASSWORD)

    def test_fecha_de_baja_bloquea(self):
        r = self.llamar(crear_alumno(fecha_baja=self.hoy - timedelta(days=1)))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['detail'], MENSAJE_PERIODO_INACTIVO)

    def test_periodo_vencido_bloquea(self):
        alumno = crear_alumno()
        PeriodoActividadUsuario.objects.create(
            usuario=alumno,
            fecha_inicio=self.hoy - timedelta(days=60),
            fecha_fin=self.hoy - timedelta(days=1),
            activo=True,
        )
        r = self.llamar(alumno)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['detail'], MENSAJE_PERIODO_INACTIVO)

    def test_periodo_vigente_accede(self):
        alumno = crear_alumno()
        PeriodoActividadUsuario.objects.create(
            usuario=alumno,
            fecha_inicio=self.hoy - timedelta(days=5),
            fecha_fin=None,
            activo=True,
        )
        self.assertEqual(self.llamar(alumno).status_code, 200)

    def test_otro_rol_no_accede(self):
        r = self.llamar(crear_alumno(username='of1', numero_control=None,
                                     rol='OFICINA_TITULACION'))
        self.assertEqual(r.status_code, 403)


class LoginEstadoDeCuentaTests(TestCase):
    def login(self, alumno):
        return APIClient().post(
            URL_LOGIN,
            {'username': alumno.username, 'password': PASSWORD},
            format='json',
        )

    def test_login_normal(self):
        self.assertEqual(self.login(crear_alumno()).status_code, 200)

    def test_login_con_password_temporal_si_entra(self):
        # Debe poder entrar para llegar a la pantalla de cambio obligatorio.
        r = self.login(crear_alumno(debe_cambiar_password=True))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['requires_password_change'])

    def test_login_fuera_de_periodo_es_403_con_motivo(self):
        hoy = timezone.localdate()
        r = self.login(crear_alumno(fecha_baja=hoy - timedelta(days=1)))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['detail'], MENSAJE_PERIODO_INACTIVO)


class TodosLosEndpointsDeAlumnosExigenIsAlumnoTests(TestCase):
    """
    Evita la regresión silenciosa: si alguien agrega un endpoint a
    api/alumnos/urls.py sin IsAlumno, también quedaría sin las reglas de
    cuenta (contraseña pendiente, periodo inactivo).
    """

    def test_cada_vista_declara_is_alumno(self):
        sin_is_alumno = []

        for patron in alumnos_urls.urlpatterns:
            vista = getattr(patron.callback, 'view_class', None)
            if vista is None or vista.__name__ in SIN_PERMISOS_POR_DISENO:
                continue
            if IsAlumno not in getattr(vista, 'permission_classes', []):
                sin_is_alumno.append(vista.__name__)

        self.assertEqual(sin_is_alumno, [])