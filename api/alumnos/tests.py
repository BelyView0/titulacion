"""
Pruebas de la API móvil de alumnos: destinos de notificación, marcado de
leídas, permisos de documentos y registro de push.

Ejecutar:  python manage.py test api.alumnos
"""
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from administracion.models import Usuario
from alumnos.destinos import destino_app
from alumnos.models import DispositivoPush, Notificacion
from alumnos.push import enviar_push_notificacion

URL_NOTIFICACIONES = '/api/v1/alumnos/notificaciones/'
URL_MARCAR_LEIDAS = '/api/v1/alumnos/notificaciones/marcar-leidas/'
URL_DOCUMENTOS = '/api/v1/alumnos/documentos/'
URL_PUSH_REGISTRAR = '/api/v1/alumnos/push/registrar/'
TOKEN_EXPO = 'ExponentPushToken[abcdefghijklmnopqrstuv]'


def crear_alumno(verificado=True, **extra):
    datos = {
        'username': '20990001',
        'password': 'Clave-segura-123',
        'rol': 'ALUMNO',
        'numero_control': '20990001',
        'debe_cambiar_password': False,
        'email': 'alumno@example.com',
        'email_verificado': verificado,
    }
    datos.update(extra)
    return Usuario.objects.create_user(**datos)


class DestinoAppTests(SimpleTestCase):
    def test_expediente(self):
        d = destino_app(reverse('alumnos:expediente'))
        self.assertEqual(d, {'pantalla': 'EXPEDIENTE', 'params': {}})

    def test_seguimiento(self):
        self.assertEqual(
            destino_app(reverse('alumnos:timeline'))['pantalla'], 'SEGUIMIENTO'
        )

    def test_inicio(self):
        self.assertEqual(
            destino_app(reverse('alumnos:dashboard'))['pantalla'], 'INICIO'
        )

    def test_documento_lleva_su_id(self):
        d = destino_app(reverse('alumnos:documento_cargar', args=[7]))
        self.assertEqual(d['pantalla'], 'EXPEDIENTE')
        self.assertEqual(d['params'], {'documento_id': 7})

    def test_ignora_query_string(self):
        url = reverse('alumnos:expediente') + '?x=1'
        self.assertEqual(destino_app(url)['pantalla'], 'EXPEDIENTE')

    def test_vacia_o_desconocida_cae_en_notificaciones(self):
        for url in ('', None, '/ruta/que/no/existe/'):
            self.assertEqual(destino_app(url)['pantalla'], 'NOTIFICACIONES')

    def test_ruta_de_otro_rol_cae_en_notificaciones(self):
        url = reverse('oficina_titulacion:citas_pendientes')
        self.assertEqual(destino_app(url)['pantalla'], 'NOTIFICACIONES')


@override_settings(PUSH_HABILITADO=False)
class NotificacionesApiTests(TestCase):
    def setUp(self):
        self.alumno = crear_alumno()
        self.client = APIClient()
        self.client.force_authenticate(user=self.alumno)

        self.n1 = Notificacion.objects.create(
            destinatario=self.alumno, titulo='Uno', mensaje='m1',
            url_relacionada=reverse('alumnos:expediente'),
        )
        self.n2 = Notificacion.objects.create(
            destinatario=self.alumno, titulo='Dos', mensaje='m2',
        )

    def no_leidas(self):
        return Notificacion.objects.filter(
            destinatario=self.alumno, leida=False
        ).count()

    def test_listar_no_marca_como_leidas_por_defecto(self):
        r = self.client.get(URL_NOTIFICACIONES)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['unread'], 2)
        self.assertEqual(self.no_leidas(), 2)

    def test_incluye_destino(self):
        r = self.client.get(URL_NOTIFICACIONES)
        por_titulo = {n['titulo']: n for n in r.data['notificaciones']}
        self.assertEqual(por_titulo['Uno']['destino']['pantalla'], 'EXPEDIENTE')
        self.assertEqual(por_titulo['Dos']['destino']['pantalla'], 'NOTIFICACIONES')

    def test_marcar_leidas_explicito_en_el_get(self):
        r = self.client.get(URL_NOTIFICACIONES, {'marcar_leidas': '1'})
        self.assertEqual(r.data['unread'], 0)
        self.assertEqual(len(r.data['notificaciones']), 2)
        self.assertEqual(self.no_leidas(), 0)

    def test_post_marca_solo_los_ids_indicados(self):
        r = self.client.post(URL_MARCAR_LEIDAS, {'ids': [self.n1.id]}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {'marcadas': 1, 'unread': 1})
        self.n1.refresh_from_db()
        self.n2.refresh_from_db()
        self.assertTrue(self.n1.leida)
        self.assertFalse(self.n2.leida)

    def test_post_sin_ids_marca_todas(self):
        r = self.client.post(URL_MARCAR_LEIDAS, {}, format='json')
        self.assertEqual(r.data, {'marcadas': 2, 'unread': 0})

    def test_post_no_toca_notificaciones_de_otro_usuario(self):
        otro = crear_alumno(username='20990002', numero_control='20990002',
                            email='otro@example.com')
        ajena = Notificacion.objects.create(
            destinatario=otro, titulo='Ajena', mensaje='x',
        )
        r = self.client.post(URL_MARCAR_LEIDAS, {'ids': [ajena.id]}, format='json')
        self.assertEqual(r.data['marcadas'], 0)
        ajena.refresh_from_db()
        self.assertFalse(ajena.leida)

    def test_post_ids_invalidos_es_400(self):
        for ids in ('1,2', ['a'], {'x': 1}):
            r = self.client.post(URL_MARCAR_LEIDAS, {'ids': ids}, format='json')
            self.assertEqual(r.status_code, 400, ids)

    def test_requiere_correo_verificado(self):
        sin_verificar = crear_alumno(
            verificado=False, username='20990003', numero_control='20990003',
            email='sin@example.com',
        )
        self.client.force_authenticate(user=sin_verificar)
        self.assertEqual(
            self.client.post(URL_MARCAR_LEIDAS, {}, format='json').status_code, 403
        )


@override_settings(PUSH_HABILITADO=False)
class DocumentosCorreoVerificadoTests(TestCase):
    def test_sin_correo_verificado_es_403(self):
        client = APIClient()
        client.force_authenticate(user=crear_alumno(verificado=False))
        self.assertEqual(client.get(URL_DOCUMENTOS).status_code, 403)

    def test_con_correo_verificado_es_200(self):
        client = APIClient()
        client.force_authenticate(user=crear_alumno())
        self.assertEqual(client.get(URL_DOCUMENTOS).status_code, 200)


class RegistroPushTests(TestCase):
    def setUp(self):
        self.alumno = crear_alumno(verificado=False)
        self.client = APIClient()
        self.client.force_authenticate(user=self.alumno)

    def test_token_nativo_se_rechaza_con_mensaje_claro(self):
        r = self.client.post(
            URL_PUSH_REGISTRAR,
            {'token': 'fcm:APA91bH...', 'plataforma': 'android'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('Expo', r.data['detail'])
        self.assertIn('token', r.data['errors'])

    def test_plataforma_invalida(self):
        r = self.client.post(
            URL_PUSH_REGISTRAR,
            {'token': TOKEN_EXPO, 'plataforma': 'windows'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('plataforma', r.data['errors'])

    def test_registro_valido(self):
        r = self.client.post(
            URL_PUSH_REGISTRAR,
            {'token': TOKEN_EXPO, 'plataforma': 'android'},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(
            DispositivoPush.objects.filter(
                token=TOKEN_EXPO, usuario=self.alumno, activo=True
            ).exists()
        )


@override_settings(PUSH_HABILITADO=False)
class PushLlevaDestinoTests(TestCase):
    def test_payload_incluye_pantalla_y_destino(self):
        alumno = crear_alumno()
        DispositivoPush.objects.create(
            usuario=alumno, token=TOKEN_EXPO, plataforma='android'
        )
        n = Notificacion.objects.create(
            destinatario=alumno, titulo='Cita', mensaje='Confirma tu cita',
            url_relacionada=reverse('alumnos:expediente'),
        )

        respuesta = mock.Mock(status_code=200)
        respuesta.json.return_value = {'data': [{'status': 'ok', 'id': 'ticket-1'}]}

        # `connection` se parchea porque el envío la cierra al terminar
        # (corre en un hilo con su propia conexión) y aquí rompería la prueba.
        with mock.patch('alumnos.push.post_expo', return_value=respuesta) as post, \
                mock.patch('alumnos.push.connection'):
            enviar_push_notificacion(n.pk)

        mensajes = post.call_args[0][1]
        self.assertEqual(len(mensajes), 1)
        data = mensajes[0]['data']
        self.assertEqual(data['pantalla'], 'EXPEDIENTE')
        self.assertEqual(data['destino'], {'pantalla': 'EXPEDIENTE', 'params': {}})
        self.assertEqual(data['notificacion_id'], n.pk)
        self.assertEqual(mensajes[0]['priority'], 'high')
