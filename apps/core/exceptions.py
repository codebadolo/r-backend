from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


class RegleMetier(Exception):
    """Violation d'une règle du cahier des charges ; renvoyée en 400 avec un message clair."""

    def __init__(self, message, code="regle_metier"):
        super().__init__(message)
        self.message = message
        self.code = code


def gestionnaire_exceptions(exc, context):
    if isinstance(exc, RegleMetier):
        return Response({"detail": exc.message, "code": exc.code}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, DjangoValidationError):
        return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
    return exception_handler(exc, context)
