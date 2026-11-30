"""
Django settings for Sistema de Gestión de Titulación - ITA (SIGET)

Toda la configuración sensible o que cambia entre entornos se lee de
variables de entorno (ver .env.example). En desarrollo basta con poner
DJANGO_DEBUG=True; en producción (DJANGO_DEBUG=False) faltar una variable
obligatoria detiene el arranque con un mensaje claro.
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from titulacion.db_config import build_django_database

BASE_DIR = Path(__file__).resolve().parent.parent


# ─────────────────────────────────────────────────────────────
# Utilidades de entorno
# ─────────────────────────────────────────────────────────────

def _cargar_dotenv(ruta):
    """Carga un archivo .env simple (CLAVE=valor) sin pisar variables ya definidas."""
    if not ruta.is_file():
        return

    for linea in ruta.read_text(encoding='utf-8').splitlines():
        linea = linea.strip()

        if not linea or linea.startswith('#') or '=' not in linea:
            continue

        clave, _, valor = linea.partition('=')
        valor = valor.strip()

        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ('"', "'"):
            valor = valor[1:-1]

        os.environ.setdefault(clave.strip(), valor)


_cargar_dotenv(BASE_DIR / '.env')


def env_bool(nombre, defecto=False):
    valor = os.environ.get(nombre)

    if valor is None or valor == '':
        return defecto

    return valor.strip().lower() in ('1', 'true', 'yes', 'si', 'sí', 'on')


def env_int(nombre, defecto):
    try:
        return int(os.environ.get(nombre, defecto))
    except (TypeError, ValueError):
        return defecto


def env_list(nombre, defecto=''):
    return [
        elemento.strip()
        for elemento in os.environ.get(nombre, defecto).split(',')
        if elemento.strip()
    ]


# ─────────────────────────────────────────────────────────────
# Básicos
# ─────────────────────────────────────────────────────────────

# Producción por omisión: hay que pedir DEBUG de forma explícita.
DEBUG = env_bool('DJANGO_DEBUG', False)

_SECRET_KEY_DESARROLLO = 'django-insecure-solo-para-desarrollo-local-no-usar-en-produccion'

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')

if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            'Falta DJANGO_SECRET_KEY. Genera una con: '
            'python -c "import secrets; print(secrets.token_urlsafe(64))"'
        )
    SECRET_KEY = _SECRET_KEY_DESARROLLO

if not DEBUG and len(SECRET_KEY) < 32:
    # administracion/crypto.py deriva su llave de los primeros 32 caracteres.
    raise ImproperlyConfigured('DJANGO_SECRET_KEY debe tener al menos 32 caracteres.')

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS')

if not ALLOWED_HOSTS:
    if not DEBUG:
        raise ImproperlyConfigured(
            'Falta DJANGO_ALLOWED_HOSTS (dominios separados por coma, '
            'p. ej. titulacion.ejemplo.edu.mx).'
        )
    ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]']

# Orígenes https de confianza para formularios web (p. ej. https://titulacion.ejemplo.edu.mx)
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'administracion',
    'expediente',
    'alumnos',
    'oficina_titulacion',
    'finanzas',
    'centro_computo',
    'centro_informacion',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
]

MIDDLEWARE = [
    # Antes que todo: responde /healthz/ sin validar Host ni redirigir a https
    # (el balanceador consulta por IP interna y por http).
    'titulacion.health.HealthCheckMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'administracion.middleware.ForcePasswordChangeMiddleware',
    'administracion.middleware.ForceEmailVerificationMiddleware',
    'administracion.middleware.ForceEmailConfigMiddleware',
    'administracion.middleware.ForceInitialSetupMiddleware',
    'administracion.middleware.ForceUserActivityMiddleware',
]

ROOT_URLCONF = 'titulacion.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'expediente.context_processors.notificaciones_context',
                'administracion.context_processors.global_config',
            ],
        },
    },
]

WSGI_APPLICATION = 'titulacion.wsgi.application'


# ─────────────────────────────────────────────────────────────
# Base de datos
# ─────────────────────────────────────────────────────────────
# Con DB_NAME definido se usa PostgreSQL por variables de entorno (AWS RDS).
# Sin DB_NAME se conserva el comportamiento anterior (config/database.json o
# SQLite), que solo es válido en desarrollo.

if os.environ.get('DB_NAME'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ['DB_NAME'],
            'USER': os.environ.get('DB_USER', ''),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
            # Reutiliza conexiones entre peticiones (menos carga en RDS).
            'CONN_MAX_AGE': env_int('DB_CONN_MAX_AGE', 60),
            'CONN_HEALTH_CHECKS': True,
            'OPTIONS': {
                # RDS acepta TLS; usa 'verify-full' + DB_SSLROOTCERT si tienes el bundle.
                'sslmode': os.environ.get('DB_SSLMODE', 'require'),
                **(
                    {'sslrootcert': os.environ['DB_SSLROOTCERT']}
                    if os.environ.get('DB_SSLROOTCERT') else {}
                ),
            },
        }
    }
else:
    DATABASES = build_django_database()

    if (
        not DEBUG
        and DATABASES['default']['ENGINE'].endswith('sqlite3')
        and not env_bool('ALLOW_SQLITE')
    ):
        raise ImproperlyConfigured(
            'Producción requiere PostgreSQL: define DB_NAME, DB_USER, '
            'DB_PASSWORD, DB_HOST y DB_PORT (o ALLOW_SQLITE=True solo para pruebas).'
        )

AUTH_USER_MODEL = 'administracion.Usuario'

LOGIN_URL = '/auth/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/auth/login/'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'titulacion.validators.ComplexPasswordValidator'},
]

PASSWORD_RESET_TIMEOUT = 300


# ─────────────────────────────────────────────────────────────
# Caché (la usan los límites de intentos de la API)
# ─────────────────────────────────────────────────────────────
# Con varios procesos/contenedores la caché en memoria no sirve para limitar
# intentos: cada proceso tendría su propio contador. Redis (REDIS_URL) o, en su
# defecto, una tabla en la base de datos (python manage.py createcachetable).

if os.environ.get('REDIS_URL'):
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': os.environ['REDIS_URL'],
        }
    }
elif DEBUG or 'test' in sys.argv:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
            'LOCATION': 'django_cache_table',
        }
    }


# ─────────────────────────────────────────────────────────────
# API REST
# ─────────────────────────────────────────────────────────────

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    # Solo limita las vistas que declaran `throttle_scope` (login, recuperación
    # de contraseña y códigos de verificación); el resto no se ve afectado.
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.ScopedRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'login': '10/min',
        'password_reset': '10/min',
        'verificar_correo': '10/min',
    },
    # Cuántos proxies hay delante de la app (el balanceador de AWS = 1). Sin esto
    # todos los usuarios compartirían la IP del balanceador y su cupo de intentos.
    'NUM_PROXIES': env_int('API_NUM_PROXIES', 0 if DEBUG else 1),
    # Formato único de error: {"detail": "...", "errors": {campo: "..."}}
    'EXCEPTION_HANDLER': 'api.exceptions.exception_handler_api',
}

if not DEBUG:
    # Sin la interfaz navegable de DRF en producción.
    REST_FRAMEWORK['DEFAULT_RENDERER_CLASSES'] = (
        'rest_framework.renderers.JSONRenderer',
    )

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),

    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,

    'AUTH_HEADER_TYPES': ('Bearer',),

    'UPDATE_LAST_LOGIN': True,
}

LANGUAGE_CODE = 'es-mx'
TIME_ZONE = 'America/Mexico_City'
USE_I18N = True
USE_TZ = True


# ─────────────────────────────────────────────────────────────
# Archivos estáticos y archivos subidos (media)
# ─────────────────────────────────────────────────────────────

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# static/ contiene logos y fuentes que usan plantillas y PDFs (no viene en el repo
# de código: cópiala al proyecto antes de construir la imagen).
STATICFILES_DIRS = [BASE_DIR / 'static'] if (BASE_DIR / 'static').is_dir() else []

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    # Sin "manifest": una plantilla que pida un archivo inexistente no tumba la página.
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

AWS_STORAGE_BUCKET_NAME = os.environ.get('AWS_STORAGE_BUCKET_NAME', '')

if AWS_STORAGE_BUCKET_NAME:
    # Documentos de alumnos en un bucket S3 PRIVADO. Las URLs que devuelve la
    # app son firmadas y caducan (AWS_QUERYSTRING_EXPIRE). Credenciales: rol IAM
    # de la tarea/instancia (no pongas llaves en el .env).
    STORAGES['default'] = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'bucket_name': AWS_STORAGE_BUCKET_NAME,
            'region_name': os.environ.get('AWS_S3_REGION_NAME', 'us-east-1'),
            'default_acl': None,
            'querystring_auth': True,
            'querystring_expire': env_int('AWS_QUERYSTRING_EXPIRE', 3600),
            'file_overwrite': False,
            'signature_version': 's3v4',
            'object_parameters': {'ServerSideEncryption': 'AES256'},
        },
    }
elif not DEBUG and not env_bool('ALLOW_LOCAL_MEDIA'):
    raise ImproperlyConfigured(
        'Producción requiere AWS_STORAGE_BUCKET_NAME para guardar los documentos '
        '(el disco del contenedor se pierde al reiniciar). '
        'Solo para pruebas: ALLOW_LOCAL_MEDIA=True.'
    )

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ─────────────────────────────────────────────────────────────
# Correo
# ─────────────────────────────────────────────────────────────
# El servidor SMTP real se captura en el panel de administración (se guarda
# cifrado en base de datos); estas variables son solo el respaldo.

EMAIL_BACKEND = 'administracion.backends.DynamicEmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = env_int('EMAIL_PORT', 587)
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_TIMEOUT = env_int('EMAIL_TIMEOUT', 15)  # un SMTP lento no debe colgar un worker
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'SIGET <noreply@localhost>')
EMAIL_SUBJECT_PREFIX = '[SIGET] '

DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# Pago de titulación — preficha de depósito
PAGO_TITULACION_MONTO_DEFAULT = os.environ.get('PAGO_TITULACION_MONTO_DEFAULT', '2700.00')
PAGO_TITULACION_BANCO = os.environ.get('PAGO_TITULACION_BANCO', 'BANAMEX')
PAGO_TITULACION_SUCURSAL = os.environ.get('PAGO_TITULACION_SUCURSAL', '0648')
PAGO_TITULACION_CUENTA = os.environ.get('PAGO_TITULACION_CUENTA', '6530500')

PUSH_HABILITADO = env_bool('PUSH_HABILITADO', True)
PUSH_MAX_HILOS = env_int('PUSH_MAX_HILOS', 4)


# ─────────────────────────────────────────────────────────────
# Seguridad HTTP (solo con DEBUG=False)
# ─────────────────────────────────────────────────────────────

if not DEBUG:
    # El balanceador termina TLS y avisa con X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)

    # DJANGO_SECURE_COOKIES=False solo para probar por http en local.
    SESSION_COOKIE_SECURE = env_bool('DJANGO_SECURE_COOKIES', True)
    CSRF_COOKIE_SECURE = env_bool('DJANGO_SECURE_COOKIES', True)
    SESSION_COOKIE_HTTPONLY = True

    # HSTS: empieza en 30 días; sube a 31536000 cuando todo funcione bien.
    SECURE_HSTS_SECONDS = env_int('SECURE_HSTS_SECONDS', 2592000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', False)
    SECURE_HSTS_PRELOAD = False

    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'


# ─────────────────────────────────────────────────────────────
# Logs (a la salida estándar: CloudWatch los recoge solo)
# ─────────────────────────────────────────────────────────────

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'estandar': {
            'format': '%(asctime)s %(levelname)s %(name)s: %(message)s',
        },
    },
    'handlers': {
        'consola': {
            'class': 'logging.StreamHandler',
            'formatter': 'estandar',
        },
    },
    'root': {
        'handlers': ['consola'],
        'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO'),
    },
    'loggers': {
        'django.request': {
            'handlers': ['consola'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
