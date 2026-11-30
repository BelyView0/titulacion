"""Generación de PDFs — Oficina de Titulación."""
from io import BytesIO
import os

from django.conf import settings
from django.core.files.base import ContentFile
from django.template.loader import render_to_string
from django.utils import timezone
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from xhtml2pdf import pisa

from administracion.pdf_oficio import link_callback


try:
    _font_path = os.path.relpath(
        os.path.join(settings.BASE_DIR, 'static', 'fonts', 'NotoSans-Regular.ttf')
    )
    if 'Noto Sans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Noto Sans', _font_path))
except Exception:
    pass


MESES_ES = (
    '', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
)


def _html_to_pdf(html):
    result = BytesIO()
    pdf = pisa.pisaDocument(
        BytesIO(html.encode('UTF-8')),
        result,
        link_callback=link_callback,
    )
    if pdf.err or not result.getvalue():
        return None
    return ContentFile(result.getvalue())


def _numero_a_texto(n):
    unidades = {
        1: 'un', 2: 'dos', 3: 'tres', 4: 'cuatro', 5: 'cinco',
        6: 'seis', 7: 'siete', 8: 'ocho', 9: 'nueve', 10: 'diez',
        11: 'once', 12: 'doce', 13: 'trece', 14: 'catorce', 15: 'quince',
        16: 'dieciséis', 17: 'diecisiete', 18: 'dieciocho', 19: 'diecinueve',
        20: 'veinte', 21: 'veintiún', 22: 'veintidós', 23: 'veintitrés',
        24: 'veinticuatro', 25: 'veinticinco', 26: 'veintiséis',
        27: 'veintisiete', 28: 'veintiocho', 29: 'veintinueve', 30: 'treinta',
        31: 'treinta y un',
    }
    return unidades.get(n, str(n))


def _datos_jefe_escolares(config):
    from administracion.models import ContactoArea

    nombre = (config.jefe_escolares_nombre if config else '') or ''
    cargo = (
        (config.jefe_escolares_cargo if config else '')
        or 'Jefe del Departamento de Servicios Escolares'
    )
    if not nombre:
        contacto = ContactoArea.servicios_escolares()
        if contacto:
            nombre = contacto.nombre_responsable
    if not nombre:
        nombre = 'Martín Rojas Ramírez'
    return nombre, cargo


def _ruta_local(campo):
    """
    Ruta de archivo local de un ImageField/FileField.

    Con almacenamiento en disco usa `campo.path`. Con S3 (que no tiene rutas
    locales) descarga el archivo a un temporal y devuelve esa ruta.
    """
    import os
    import tempfile

    try:
        return campo.path
    except (NotImplementedError, ValueError, AttributeError):
        pass

    sufijo = os.path.splitext(campo.name or '')[1] or '.png'
    fd, ruta = tempfile.mkstemp(suffix=sufijo)

    with os.fdopen(fd, 'wb') as destino:
        campo.open('rb')
        try:
            destino.write(campo.read())
        finally:
            campo.close()

    return ruta


def _recortar_bordes_blancos(ruta_imagen):
    """
    Recorta márgenes blancos/transparentes de una imagen institucional.
    Devuelve ruta a un PNG temporal (o la original si no hay nada que recortar).
    """
    import os
    import tempfile

    from PIL import Image, ImageChops

    if not ruta_imagen or not os.path.isfile(ruta_imagen):
        return None

    im = Image.open(ruta_imagen)
    if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
        rgba = im.convert('RGBA')
        fondo = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
        im = Image.alpha_composite(fondo, rgba).convert('RGB')
    else:
        im = im.convert('RGB')

    bg = Image.new('RGB', im.size, (255, 255, 255))
    diff = ImageChops.difference(im, bg)
    # Sensibilidad a blancos casi puros
    diff = ImageChops.add(diff, diff, 2.0, -25)
    bbox = diff.getbbox()
    if bbox:
        im = im.crop(bbox)

    fd, tmp_path = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    im.save(tmp_path, format='PNG', optimize=True)
    return tmp_path


def _preparar_pie_ancho_pagina(ruta_imagen, ancho_pt=584):
    """
    Recorta blancos y redimensiona el pie al ancho exacto de la hoja (pt≈px a 72dpi)
    para que xhtml2pdf lo dibuje de lado a lado sin depender de width CSS.
    """
    import os
    import tempfile

    from PIL import Image

    ruta = _recortar_bordes_blancos(ruta_imagen)
    if not ruta:
        return None, None

    im = Image.open(ruta).convert('RGB')
    w, h = im.size
    if w <= 0:
        return ruta, None

    nuevo_alto = max(1, int(round(ancho_pt * h / float(w))))
    im = im.resize((int(ancho_pt), nuevo_alto), Image.Resampling.LANCZOS)

    fd, tmp_path = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    im.save(tmp_path, format='PNG', dpi=(72, 72), optimize=True)

    if ruta != ruta_imagen:
        try:
            os.unlink(ruta)
        except OSError:
            pass

    return tmp_path, nuevo_alto


def generar_constancia_no_inconveniencia_pdf(expediente):
    """Genera PDF de constancia de no inconveniencia (formato Servicios Escolares)."""
    import os

    from administracion.models import ConfiguracionInstitucional

    alumno = expediente.alumno
    config = ConfiguracionInstitucional.objects.first()
    ahora = timezone.localtime(timezone.now())
    jefe_nombre, jefe_cargo = _datos_jefe_escolares(config)

    # Un poco más grande, centrado respecto al texto
    ANCHO_PIE_PT = 530

    temps = []
    try:
        encabezado_path = None
        pie_path = None
        pie_alto = None
        if config and config.imagen_encabezado:
            encabezado_path = _ruta_local(config.imagen_encabezado)
        if config and config.imagen_pie_pagina:
            pie_path, pie_alto = _preparar_pie_ancho_pagina(
                _ruta_local(config.imagen_pie_pagina), ancho_pt=ANCHO_PIE_PT,
            )
            if pie_path:
                temps.append(pie_path)

        html = render_to_string(
            'oficina_titulacion/pdf/constancia_no_inconveniencia.html',
            {
                'expediente': expediente,
                'alumno': alumno,
                'config': config,
                'fecha_corta': ahora.strftime('%d/%m/%Y').lstrip('0').replace('/0', '/'),
                'jefe_nombre': jefe_nombre.upper(),
                'jefe_cargo': jefe_cargo.upper(),
                'encabezado_path': encabezado_path,
                'pie_path': pie_path,
                'pie_ancho': ANCHO_PIE_PT,
                'pie_alto': pie_alto or 80,
            },
        )
        return _html_to_pdf(html)
    finally:
        for ruta in temps:
            try:
                os.unlink(ruta)
            except OSError:
                pass


# Alias usado por vistas legacy
generar_constancia_pdf = generar_constancia_no_inconveniencia_pdf


def generar_constancia_no_adeudos_pdf(expediente):
    """Genera PDF de constancia de no adeudos con firmas de las 3 áreas."""
    import os

    from administracion.models import ConfiguracionInstitucional, ContactoArea

    config = ConfiguracionInstitucional.objects.first()
    ahora = timezone.localtime(timezone.now())

    areas_orden = [
        (ContactoArea.Area.FINANZAS, 'RECURSOS FINANCIEROS'),
        (ContactoArea.Area.CENTRO_INFORMACION, 'CENTRO DE INFORMACIÓN'),
        (ContactoArea.Area.CENTRO_COMPUTO, 'LABORATORIO DE CÓMPUTO'),
    ]
    contactos = {c.area: c for c in ContactoArea.areas_adeudo()}
    firmas = []
    for codigo, etiqueta in areas_orden:
        contacto = contactos.get(codigo)
        firmas.append({
            'area': etiqueta,
            'responsable': (
                contacto.nombre_responsable if contacto
                else '________________________'
            ),
        })

    ANCHO_PIE_PT = 530
    temps = []
    try:
        encabezado_path = None
        pie_path = None
        pie_alto = None
        if config and config.imagen_encabezado:
            encabezado_path = _ruta_local(config.imagen_encabezado)
        if config and config.imagen_pie_pagina:
            pie_path, pie_alto = _preparar_pie_ancho_pagina(
                _ruta_local(config.imagen_pie_pagina), ancho_pt=ANCHO_PIE_PT,
            )
            if pie_path:
                temps.append(pie_path)

        html = render_to_string(
            'oficina_titulacion/pdf/constancia_no_adeudos.html',
            {
                'expediente': expediente,
                'config': config,
                'alumno': expediente.alumno,
                'firmas': firmas,
                'dia_texto': _numero_a_texto(ahora.day),
                'mes_texto': MESES_ES[ahora.month],
                'anio': ahora.year,
                'encabezado_path': encabezado_path,
                'pie_path': pie_path,
                'pie_ancho': ANCHO_PIE_PT,
                'pie_alto': pie_alto or 80,
            },
        )
        return _html_to_pdf(html)
    finally:
        for ruta in temps:
            try:
                os.unlink(ruta)
            except OSError:
                pass


def generar_oficio_publicacion_pdf(expediente):
    """Genera el Oficio de Autorización de Impresión (publicación)."""
    import os
    import re

    from administracion.models import ConfiguracionInstitucional

    config = ConfiguracionInstitucional.objects.first()
    alumno = expediente.alumno
    ahora = timezone.localtime()

    # Formato fecha del oficio oficial: 14/septiembre/2026
    fecha_corta = f"{ahora.day}/{MESES_ES[ahora.month]}/{ahora.year}"

    # Nombre en MAYÚSCULAS con acentos (como el oficio original)
    alumno_nombre = (alumno.get_full_name() or '').upper()
    carrera = (
        (alumno.carrera.nombre if alumno.carrera_id else '') or '________________'
    ).upper()
    modalidad = (
        (expediente.modalidad.nombre if expediente.modalidad_id else '')
        or '________________'
    ).upper()
    titulo_trabajo = (expediente.titulo_trabajo or '________________').upper()

    firmante_nombre = (
        (config.director_nombre if config and config.director_nombre else '')
        or 'Mtro. Benjamín Darío Ramírez Angulo'
    ).upper()
    cargo_cfg = (config.director_cargo if config and config.director_cargo else '').strip()
    if not cargo_cfg or cargo_cfg.lower() in {'director(a)', 'director', 'directora'}:
        cargo_cfg = 'Jefe de la División de Estudios Profesionales'
    firmante_cargo = cargo_cfg.upper()

    # Iniciales tipo BDRA/gvm a partir del nombre del firmante
    partes = [p for p in re.split(r'\s+', firmante_nombre) if p and p.lower() not in {
        'mtro.', 'mto.', 'dr.', 'dra.', 'ing.', 'lic.', 'mtra.', 'de', 'del', 'la', 'los', 'las'
    }]
    iniciales = ''.join(p[0] for p in partes[:4]) + '/gvm' if partes else 'BDRA/gvm'

    ANCHO_PIE_PT = 530
    temps = []
    try:
        encabezado_path = None
        pie_path = None
        pie_alto = None
        if config and config.imagen_encabezado:
            try:
                encabezado_path = _ruta_local(config.imagen_encabezado)
            except Exception:
                encabezado_path = None
        if config and config.imagen_pie_pagina:
            try:
                pie_path, pie_alto = _preparar_pie_ancho_pagina(
                    _ruta_local(config.imagen_pie_pagina), ancho_pt=ANCHO_PIE_PT,
                )
                if pie_path:
                    temps.append(pie_path)
            except Exception:
                pie_path = None

        html = render_to_string('oficina_titulacion/pdf/oficio_publicacion.html', {
            'encabezado_path': encabezado_path,
            'pie_path': pie_path,
            'pie_ancho': ANCHO_PIE_PT,
            'pie_alto': pie_alto or 80,
            'fecha_corta': fecha_corta,
            'alumno_nombre': alumno_nombre,
            'carrera': carrera,
            'numero_control': alumno.numero_control or alumno.username or '________',
            'modalidad': modalidad,
            'titulo_trabajo': titulo_trabajo,
            'firmante_nombre': firmante_nombre,
            'firmante_cargo': firmante_cargo,
            'iniciales': iniciales,
        })
        return _html_to_pdf(html)
    finally:
        for ruta in temps:
            try:
                os.unlink(ruta)
            except OSError:
                pass



def generar_certificacion_final_pdf(expediente):
    from administracion.models import ConfiguracionInstitucional
    from administracion.pdf_texto import nombre_documento

    config = ConfiguracionInstitucional.objects.first()
    jurado = getattr(expediente, 'jurado', None)
    alumno = expediente.alumno

    encabezado_path = None
    if config and config.imagen_encabezado:
        encabezado_path = _ruta_local(config.imagen_encabezado)

    html = render_to_string('oficina_titulacion/pdf/certificacion_exencion.html', {
        'expediente': expediente,
        'config': config,
        'alumno': alumno,
        'alumno_nombre': nombre_documento(alumno.get_full_name()),
        'carrera_nombre': (alumno.carrera.nombre if alumno.carrera_id else ''),
        'jurado': jurado,
        'encabezado_path': encabezado_path,
    })
    return _html_to_pdf(html)
