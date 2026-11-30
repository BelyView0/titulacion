from rest_framework.permissions import BasePermission

from api.authentication.permissions import CuentaHabilitada


class IsAlumno(BasePermission):
    """
    Permite el acceso únicamente a alumnos con la cuenta habilitada.

    Además del rol, exige lo que la web exige con sus middlewares: que no
    tenga pendiente el cambio obligatorio de contraseña y que esté dentro de
    su periodo activo (ver api/authentication/permissions.py). Está aquí, y no
    en cada vista, para que ningún endpoint de alumnos lo olvide.
    """

    message = "Esta operación está disponible únicamente para alumnos."

    def has_permission(self, request, view):
        user = request.user

        if not (user and user.is_authenticated and user.rol == "ALUMNO"):
            return False

        cuenta = CuentaHabilitada()
        if not cuenta.has_permission(request, view):
            self.message = cuenta.message
            return False

        return True


class IsCorreoVerificado(BasePermission):
    """
    Permite acceder únicamente a alumnos que hayan verificado
    al menos uno de sus correos electrónicos.
    """

    message = (
        'Debes verificar tu correo personal o institucional '
        'para acceder a esta sección.'
    )

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if not hasattr(user, 'requiere_verificacion_correo'):
            return False

        return not user.requiere_verificacion_correo()