"""
Reglas de estado de cuenta para la API móvil.

La web las aplica con middlewares (administracion/middleware.py), pero esos
middlewares leen `request.user` de la SESIÓN y la API usa JWT, así que con
la API no hacen nada. Aquí se aplican en la capa de DRF.

La lógica de cada regla vive en el modelo Usuario (debe_cambiar_password,
tiene_periodo_activo, requiere_verificacion_correo); este módulo solo la
hace cumplir. Así web y API no pueden diverger: si cambia la regla en el
modelo, cambian las dos.

  Middleware web                      Equivalente en la API
  ----------------------------------  --------------------------------------
  ForcePasswordChangeMiddleware       motivo_bloqueo()  -> IsAlumno
  ForceUserActivityMiddleware         motivo_bloqueo()  -> IsAlumno y login
  ForceEmailVerificationMiddleware    IsCorreoVerificado (alumnos/permissions)
  ForceEmailConfig / InitialSetup     No aplican: son solo para administradores
"""
from rest_framework.permissions import BasePermission

# Mismos textos que la web / auth.views._exige_cambio_obligatorio.
MENSAJE_CAMBIO_PASSWORD = 'Primero debes establecer tu nueva contraseña.'
MENSAJE_PERIODO_INACTIVO = (
    'Su cuenta no está activa en este periodo. Contacte al administrador.'
)


def motivo_bloqueo_periodo(user):
    """Mensaje si la cuenta está fuera de su periodo activo; si no, None."""
    if hasattr(user, 'tiene_periodo_activo') and not user.tiene_periodo_activo():
        return MENSAJE_PERIODO_INACTIVO
    return None


def motivo_bloqueo(user):
    """
    Mensaje si la cuenta no puede usar la API de datos; si no, None.

    El cambio de contraseña va primero, igual que en la web: mientras esté
    pendiente, solo se permite el flujo de cambio obligatorio.
    """
    if getattr(user, 'debe_cambiar_password', False):
        return MENSAJE_CAMBIO_PASSWORD
    return motivo_bloqueo_periodo(user)


class CuentaHabilitada(BasePermission):
    """Usuario autenticado, con contraseña vigente y dentro de su periodo."""

    def has_permission(self, request, view):
        user = request.user

        if not (user and user.is_authenticated):
            return False

        motivo = motivo_bloqueo(user)
        if motivo:
            # DRF crea una instancia de permiso por petición: es seguro.
            self.message = motivo
            return False

        return True