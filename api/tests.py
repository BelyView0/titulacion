"""
Pruebas transversales de la API móvil: formato de error, validación de PDF
y baja del push token al cerrar sesión.

Ejecutar:  python manage.py test api
"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from administracion.models import Usuario
from alumnos.models import DispositivoPush
from api.alumnos.expediente_etapas import _error_pdf
from api.exceptions import exception_handler_api

TOKEN_EXPO = 'ExponentPushToken[abcdefghijklmnopqrstuv]'


class FormatoDeErrorTests(TestCase):
    def test_validacion_de_campos_trae_detail_y_errors(self):
        r = exception_handler_api(
            ValidationError({'titulo_trabajo': ['Este campo es obligatorio.']}),
            {},
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['detail'], 'Este campo es obligatorio.')
        self.assertEqual(
            r.data['errors'], {'titulo_trabajo': 'Este campo es obligatorio.'}
        )

    def test_non_field_errors_van_en_detail(self):
        r = exception_handler_api(
            ValidationError({'non_field_errors': ['No coinciden.']}), {}
        )
        self.assertEqual(r.data, {'detail': 'No coinciden.'})

    def test_error_de_autenticacion_solo_trae_detail(self):
        r = exception_handler_api(AuthenticationFailed('Credenciales malas.'), {})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.data['detail'], 'Credenciales malas.')
        self.assertNotIn('errors', r.data)

    def test_login_incorrecto_responde_con_detail(self):
        r = APIClient().post(
            '/api/v1/auth/login/',
            {'username': 'nadie', 'password': 'x'},
            format='json',
        )
        self.assertEqual(r.status_code, 401)
        self.assertIsInstance(r.data['detail'], str)


class ValidacionPdfTests(TestCase):
    def test_pdf_valido(self):
        archivo = SimpleUploadedFile('pago.pdf', b'%PDF-1.4 contenido')
        self.assertIsNone(_error_pdf(archivo, 'El comprobante'))
        # El puntero queda al inicio para que Django guarde el archivo completo.
        self.assertEqual(archivo.read(5), b'%PDF-')

    def test_extension_incorrecta(self):
        archivo = SimpleUploadedFile('pago.png', b'%PDF-1.4')
        self.assertIn('PDF', _error_pdf(archivo, 'El comprobante'))

    def test_archivo_renombrado_a_pdf(self):
        archivo = SimpleUploadedFile('pago.pdf', b'\x89PNG\r\n')
        self.assertIn('no es un PDF válido', _error_pdf(archivo, 'El comprobante'))

    def test_excede_tamano(self):
        archivo = SimpleUploadedFile('pago.pdf', b'%PDF-' + b'0' * (10 * 1024 * 1024))
        self.assertIn('tamaño máximo', _error_pdf(archivo, 'El comprobante'))


class LogoutPushTests(TestCase):
    def setUp(self):
        self.alumno = Usuario.objects.create_user(
            username='20990001', password='Clave-segura-123', rol='ALUMNO',
            numero_control='20990001', debe_cambiar_password=False,
        )
        self.otro = Usuario.objects.create_user(
            username='20990002', password='Clave-segura-123', rol='ALUMNO',
            numero_control='20990002', debe_cambiar_password=False,
        )
        DispositivoPush.objects.create(
            usuario=self.alumno, token=TOKEN_EXPO, plataforma='android', activo=True
        )

    def test_logout_da_de_baja_el_dispositivo(self):
        refresh = str(RefreshToken.for_user(self.alumno))
        r = APIClient().post(
            '/api/v1/auth/logout/',
            {'refresh': refresh, 'push_token': TOKEN_EXPO},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(DispositivoPush.objects.filter(token=TOKEN_EXPO).exists())

    def test_logout_de_otra_cuenta_no_borra_el_dispositivo(self):
        refresh = str(RefreshToken.for_user(self.otro))
        APIClient().post(
            '/api/v1/auth/logout/',
            {'refresh': refresh, 'push_token': TOKEN_EXPO},
            format='json',
        )
        self.assertTrue(DispositivoPush.objects.filter(token=TOKEN_EXPO).exists())

    def test_logout_sin_push_token_sigue_funcionando(self):
        refresh = str(RefreshToken.for_user(self.alumno))
        r = APIClient().post(
            '/api/v1/auth/logout/', {'refresh': refresh}, format='json'
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(DispositivoPush.objects.filter(token=TOKEN_EXPO).exists())


class HealthCheckTests(TestCase):
    def test_healthz_responde_sin_sesion(self):
        r = self.client.get('/healthz/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b'ok')

    def test_healthz_no_valida_el_host(self):
        # El balanceador consulta por la IP interna del contenedor.
        r = self.client.get('/healthz/', HTTP_HOST='10.0.12.34')
        self.assertEqual(r.status_code, 200)

    def test_healthz_con_base_de_datos(self):
        r = self.client.get('/healthz/?db=1')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['db'])


class ContrasenaDeLaApiTests(TestCase):
    """La API aplica los mismos validadores de contraseña que la web."""

    def setUp(self):
        self.alumno = Usuario.objects.create_user(
            username='20990001', password='Temporal-123!', rol='ALUMNO',
            numero_control='20990001', debe_cambiar_password=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.alumno)

    def cambiar(self, clave):
        return self.client.post(
            '/api/v1/auth/force-change-password/',
            {'new_password': clave, 'confirm_password': clave},
            format='json',
        )

    def test_contrasena_debil_se_rechaza(self):
        r = self.cambiar('abc12345')  # sin mayúscula ni carácter especial
        self.assertEqual(r.status_code, 400)
        self.assertIn('detail', r.data)
        self.alumno.refresh_from_db()
        self.assertTrue(self.alumno.debe_cambiar_password)

    def test_contrasena_fuerte_se_acepta(self):
        r = self.cambiar('Nueva-Clave-456!')
        self.assertEqual(r.status_code, 200, r.data)
        self.alumno.refresh_from_db()
        self.assertFalse(self.alumno.debe_cambiar_password)
