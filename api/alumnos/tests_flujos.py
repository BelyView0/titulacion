"""
Pruebas de los flujos del expediente en la API móvil: crear expediente, cargar
documentos, enviar a revisión, citas, pago, paginación e historial.

Ejecutar:  python manage.py test api.alumnos.tests_flujos
"""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from administracion.models import Profesor, Usuario
from alumnos.models import Notificacion
from expediente.models import (
    CitaDocumentoFisico,
    Documento,
    EstadoDocumento,
    EstadoExpediente,
    Expediente,
    Modalidad,
    PlanEstudios,
    ReferenciaPago,
    TipoDocumento,
)

BASE = '/api/v1/alumnos/'
MEDIA_TMP = tempfile.mkdtemp(prefix='siget-tests-')


def pdf(nombre='archivo.pdf', contenido=b'%PDF-1.4 prueba'):
    return SimpleUploadedFile(nombre, contenido, content_type='application/pdf')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class FlujoExpedienteBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        self.alumno = Usuario.objects.create_user(
            username='20990001',
            password='Clave-segura-123',
            rol='ALUMNO',
            numero_control='20990001',
            debe_cambiar_password=False,
            email='alumno@example.com',
            email_verificado=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.alumno)

        self.plan = PlanEstudios.objects.create(nombre='2009', activo=True)
        self.otro_plan = PlanEstudios.objects.create(nombre='2024', activo=True)
        self.modalidad = Modalidad.objects.create(
            plan_estudios=self.plan, nombre='Residencia',
            clave='RESIDENCIA', activa=True,
        )
        self.modalidad_otro_plan = Modalidad.objects.create(
            plan_estudios=self.otro_plan, nombre='Tesis',
            clave='TESIS', activa=True,
        )
        self.tipo = TipoDocumento.objects.create(
            modalidad=self.modalidad,
            nombre='Acta de nacimiento',
            descripcion_ayuda='Copia legible.',
            es_obligatorio=True,
            formatos_admitidos=['pdf'],
        )
        self.asesor = Profesor.objects.create(
            first_name='Ana', last_name='Pérez', activo=True,
        )

    def datos_expediente(self, **extra):
        datos = {
            'plan_estudios': self.plan.pk,
            'modalidad': self.modalidad.pk,
            'asesor': self.asesor.pk,
            'titulo_trabajo': 'Sistema de prueba',
            'nombre_empresa': 'Empresa SA',
        }
        datos.update(extra)
        return datos

    def crear_expediente(self):
        r = self.client.post(
            BASE + 'expediente/crear/', self.datos_expediente(), format='json'
        )
        self.assertEqual(r.status_code, 201, r.data)
        return Expediente.objects.get(alumno=self.alumno)

    def poner_estado(self, expediente, estado):
        Expediente.objects.filter(pk=expediente.pk).update(estado=estado)
        expediente.refresh_from_db()


class CrearExpedienteTests(FlujoExpedienteBase):
    def test_crear_expediente(self):
        expediente = self.crear_expediente()
        self.assertEqual(
            expediente.estado, EstadoExpediente.CERTIFICADO_PENDIENTE_CITA
        )
        # Se crean los espacios de documentos de la modalidad.
        self.assertEqual(expediente.documentos.count(), 1)

    def test_segundo_expediente_es_409(self):
        self.crear_expediente()
        r = self.client.post(
            BASE + 'expediente/crear/', self.datos_expediente(), format='json'
        )
        self.assertEqual(r.status_code, 409)
        self.assertIn('detail', r.data)

    def test_modalidad_de_otro_plan_es_400_con_errors(self):
        r = self.client.post(
            BASE + 'expediente/crear/',
            self.datos_expediente(modalidad=self.modalidad_otro_plan.pk),
            format='json',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('modalidad', r.data['errors'])

    def test_campos_obligatorios(self):
        r = self.client.post(BASE + 'expediente/crear/', {}, format='json')
        self.assertEqual(r.status_code, 400)
        for campo in ('plan_estudios', 'modalidad', 'asesor',
                      'titulo_trabajo', 'nombre_empresa'):
            self.assertIn(campo, r.data['errors'])

    def test_sin_correo_verificado_es_403(self):
        Usuario.objects.filter(pk=self.alumno.pk).update(email_verificado=False)
        self.client.force_authenticate(user=Usuario.objects.get(pk=self.alumno.pk))
        r = self.client.post(
            BASE + 'expediente/crear/', self.datos_expediente(), format='json'
        )
        self.assertEqual(r.status_code, 403)

    def test_sin_expediente_detalle_es_404_con_bandera(self):
        r = self.client.get(BASE + 'expediente/')
        self.assertEqual(r.status_code, 404)
        self.assertTrue(r.data['sin_expediente'])

    def test_sin_expediente_confirmar_asistencia_tambien_lleva_bandera(self):
        r = self.client.post(BASE + 'confirmar-asistencia/')
        self.assertEqual(r.status_code, 404)
        self.assertTrue(r.data['sin_expediente'])

    def test_sin_expediente_seguimiento_es_200_con_null(self):
        r = self.client.get(BASE + 'seguimiento/')
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data['expediente'])

    def test_editar_datos_en_estado_permitido(self):
        self.crear_expediente()
        r = self.client.patch(
            BASE + 'expediente/', {'titulo_trabajo': 'Nuevo título'}, format='json'
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['expediente']['titulo_trabajo'], 'Nuevo título')

    def test_editar_datos_en_estado_no_permitido_es_403(self):
        expediente = self.crear_expediente()
        self.poner_estado(expediente, EstadoExpediente.EN_REVISION)
        r = self.client.patch(
            BASE + 'expediente/', {'titulo_trabajo': 'X'}, format='json'
        )
        self.assertEqual(r.status_code, 403)


class DocumentosYEnvioTests(FlujoExpedienteBase):
    def setUp(self):
        super().setUp()
        self.expediente = self.crear_expediente()
        self.documento = self.expediente.documentos.get()

    def url_cargar(self):
        return f'{BASE}documentos/{self.documento.pk}/cargar/'

    def test_cargar_documento_pdf(self):
        r = self.client.post(
            self.url_cargar(), {'archivo': pdf()}, format='multipart'
        )
        self.assertEqual(r.status_code, 201, r.data)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.estado, EstadoDocumento.CARGADO)
        self.assertEqual(self.documento.validacion.estado, 'PENDIENTE')

    def test_cargar_sin_archivo_es_400_con_errors(self):
        r = self.client.post(self.url_cargar(), {}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('archivo', r.data['errors'])

    def test_cargar_formato_no_admitido(self):
        r = self.client.post(
            self.url_cargar(),
            {'archivo': SimpleUploadedFile('foto.png', b'\x89PNG')},
            format='multipart',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('archivo', r.data['errors'])

    def test_cargar_requiere_correo_verificado(self):
        Usuario.objects.filter(pk=self.alumno.pk).update(email_verificado=False)
        self.client.force_authenticate(user=Usuario.objects.get(pk=self.alumno.pk))
        r = self.client.post(
            self.url_cargar(), {'archivo': pdf()}, format='multipart'
        )
        self.assertEqual(r.status_code, 403)

    def test_no_puede_cargar_documento_de_otro_alumno(self):
        otro = Usuario.objects.create_user(
            username='20990002', password='Clave-segura-123', rol='ALUMNO',
            numero_control='20990002', debe_cambiar_password=False,
            email='otro@example.com', email_verificado=True,
        )
        self.client.force_authenticate(user=otro)
        r = self.client.post(
            self.url_cargar(), {'archivo': pdf()}, format='multipart'
        )
        self.assertEqual(r.status_code, 404)

    def test_reemplazar_sube_la_version(self):
        self.client.post(self.url_cargar(), {'archivo': pdf()}, format='multipart')
        r = self.client.post(
            self.url_cargar(), {'archivo': pdf('otro.pdf')}, format='multipart'
        )
        self.assertEqual(r.status_code, 201, r.data)
        self.documento.refresh_from_db()
        self.assertEqual(self.documento.version, 2)

    def test_enviar_a_revision_antes_de_tiempo_es_400(self):
        r = self.client.post(BASE + 'expediente/enviar-documentos/')
        self.assertEqual(r.status_code, 400)

    def test_enviar_con_documentos_faltantes(self):
        self.poner_estado(self.expediente, EstadoExpediente.CARGA_DOCUMENTOS)
        r = self.client.post(BASE + 'expediente/enviar-documentos/')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['documentos_faltantes'], ['Acta de nacimiento'])

    def test_enviar_con_todo_cargado(self):
        self.poner_estado(self.expediente, EstadoExpediente.CARGA_DOCUMENTOS)
        self.client.post(self.url_cargar(), {'archivo': pdf()}, format='multipart')
        r = self.client.post(BASE + 'expediente/enviar-documentos/')
        self.assertEqual(r.status_code, 200, r.data)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.estado, EstadoExpediente.EN_REVISION)

    def test_detalle_marca_puede_cargar(self):
        r = self.client.get(BASE + 'expediente/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['puede_cargar_documentos'])
        self.assertTrue(r.data['documentos'][0]['puede_cargar'])


class CitasTests(FlujoExpedienteBase):
    def setUp(self):
        super().setUp()
        self.expediente = self.crear_expediente()
        self.cita = CitaDocumentoFisico.objects.create(
            expediente=self.expediente,
            tipo=CitaDocumentoFisico.TipoCita.CERTIFICADO,
            fecha_hora=timezone.now() + timedelta(days=3),
            lugar='Oficina de Titulación',
        )

    def test_confirmar_cita(self):
        r = self.client.post(f'{BASE}citas/{self.cita.pk}/confirmar/')
        self.assertEqual(r.status_code, 200, r.data)
        self.cita.refresh_from_db()
        self.assertEqual(
            self.cita.estado, CitaDocumentoFisico.EstadoCita.CONFIRMADA_ALUMNO
        )

    def test_confirmar_dos_veces_es_400(self):
        self.client.post(f'{BASE}citas/{self.cita.pk}/confirmar/')
        r = self.client.post(f'{BASE}citas/{self.cita.pk}/confirmar/')
        self.assertEqual(r.status_code, 400)

    def test_reprogramar_exige_motivo(self):
        r = self.client.post(
            f'{BASE}citas/{self.cita.pk}/reprogramar/', {}, format='json'
        )
        self.assertEqual(r.status_code, 400)

    def test_reprogramar_con_motivo_y_fecha(self):
        r = self.client.post(
            f'{BASE}citas/{self.cita.pk}/reprogramar/',
            {
                'propuesta_notas': 'Tengo examen',
                'propuesta_fecha': '2030-01-10T10:00',
            },
            format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.cita.refresh_from_db()
        self.assertEqual(
            self.cita.estado,
            CitaDocumentoFisico.EstadoCita.REPROGRAMACION_SOLICITADA,
        )
        self.assertIsNotNone(self.cita.propuesta_alumno_fecha)

    def test_reprogramar_fecha_invalida(self):
        r = self.client.post(
            f'{BASE}citas/{self.cita.pk}/reprogramar/',
            {'propuesta_notas': 'Motivo', 'propuesta_fecha': 'mañana'},
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_no_puede_tocar_cita_de_otro_alumno(self):
        otro = Usuario.objects.create_user(
            username='20990002', password='Clave-segura-123', rol='ALUMNO',
            numero_control='20990002', debe_cambiar_password=False,
            email='otro@example.com', email_verificado=True,
        )
        self.client.force_authenticate(user=otro)
        r = self.client.post(f'{BASE}citas/{self.cita.pk}/confirmar/')
        self.assertEqual(r.status_code, 404)


class PagoTests(FlujoExpedienteBase):
    def setUp(self):
        super().setUp()
        self.expediente = self.crear_expediente()
        self.poner_estado(self.expediente, EstadoExpediente.PAGO_PENDIENTE)

    def crear_referencia(self):
        return ReferenciaPago.objects.create(
            expediente=self.expediente, folio='F-001',
            referencia_bancaria='REF123', monto='1500.00',
        )

    def test_subir_comprobante_sin_preficha_es_400(self):
        r = self.client.post(
            BASE + 'expediente/subir-pago/',
            {'comprobante_pago': pdf()}, format='multipart',
        )
        self.assertEqual(r.status_code, 400)

    def test_subir_comprobante(self):
        self.crear_referencia()
        r = self.client.post(
            BASE + 'expediente/subir-pago/',
            {'comprobante_pago': pdf()}, format='multipart',
        )
        self.assertEqual(r.status_code, 201, r.data)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.pago_validado, 'CARGADO')

    def test_comprobante_no_pdf_real_es_400(self):
        self.crear_referencia()
        r = self.client.post(
            BASE + 'expediente/subir-pago/',
            {'comprobante_pago': pdf(contenido=b'no soy pdf')},
            format='multipart',
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('PDF', r.data['detail'])

    def test_comprobante_ya_en_revision(self):
        self.crear_referencia()
        self.client.post(
            BASE + 'expediente/subir-pago/',
            {'comprobante_pago': pdf()}, format='multipart',
        )
        r = self.client.post(
            BASE + 'expediente/subir-pago/',
            {'comprobante_pago': pdf()}, format='multipart',
        )
        self.assertEqual(r.status_code, 400)

    def test_enlace_de_preficha_requiere_referencia(self):
        r = self.client.get(BASE + 'expediente/preficha-pago/')
        self.assertEqual(r.status_code, 400)

    def test_enlace_de_preficha_con_referencia(self):
        self.crear_referencia()
        r = self.client.get(BASE + 'expediente/preficha-pago/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('/preficha-pago/descargar/', r.data['url'])

    def test_descarga_con_token_invalido_es_404(self):
        r = APIClient().get(
            BASE + 'expediente/preficha-pago/descargar/token-falso/'
        )
        self.assertEqual(r.status_code, 404)


class PaginacionTests(FlujoExpedienteBase):
    def test_notificaciones_paginan_con_limit_y_offset(self):
        for i in range(5):
            Notificacion.objects.create(
                destinatario=self.alumno, titulo=f'N{i}', mensaje='m'
            )

        r = self.client.get(BASE + 'notificaciones/?limit=2&offset=0')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['notificaciones']), 2)
        self.assertEqual(r.data['total'], 5)
        self.assertTrue(r.data['hay_mas'])

        r = self.client.get(BASE + 'notificaciones/?limit=2&offset=4')
        self.assertEqual(len(r.data['notificaciones']), 1)
        self.assertFalse(r.data['hay_mas'])

    def test_notificacion_trae_fecha_iso(self):
        Notificacion.objects.create(
            destinatario=self.alumno, titulo='N', mensaje='m'
        )
        r = self.client.get(BASE + 'notificaciones/')
        fecha = r.json()['notificaciones'][0]['fecha']
        # ISO 8601: AAAA-MM-DDTHH:MM:SS...
        self.assertRegex(fecha, r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}')

    def test_limit_invalido_usa_el_valor_por_defecto(self):
        r = self.client.get(BASE + 'notificaciones/?limit=abc&offset=-3')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['offset'], 0)

    def test_historial_trae_paginacion(self):
        self.crear_expediente()
        r = self.client.get(BASE + 'expediente/historial/?limit=1')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['historial']), 1)
        self.assertGreaterEqual(r.data['total'], 1)
        self.assertEqual(r.data['limit'], 1)
        self.assertIn('hay_mas', r.data)
