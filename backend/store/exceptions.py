"""Consistent API error envelope.

All API errors are shaped as:
    { "error": { "code": "...", "message": "...", "fields": { ... } } }
so the frontend has one error parser.
"""
from rest_framework import exceptions as drf_exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .services.errors import ServiceError


STATUS_CODES = {
    400: 'VALIDATION_ERROR',
    401: 'UNAUTHENTICATED',
    403: 'PERMISSION_DENIED',
    404: 'NOT_FOUND',
    405: 'METHOD_NOT_ALLOWED',
    409: 'CONFLICT',
    429: 'THROTTLED',
    500: 'SERVER_ERROR',
}


def _first_message(detail):
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict):
        # Prefer a generic detail/message key, otherwise first field message.
        for key in ('detail', 'message', 'non_field_errors'):
            if key in detail:
                return _first_message(detail[key])
        for value in detail.values():
            return _first_message(value)
    return 'Request failed.'


def api_exception_handler(exc, context):
    if isinstance(exc, ServiceError):
        payload = {'error': {'code': exc.code, 'message': exc.message}}
        if exc.fields:
            payload['error']['fields'] = exc.fields
        return Response(payload, status=exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        # Unhandled exception — let Django's 500 handling take over.
        return None

    if isinstance(exc, drf_exceptions.Throttled):
        wait = int(getattr(exc, 'wait', 0) or 0)
        message = f'Too many requests. Try again in {wait} seconds.' if wait else 'Too many requests.'
    else:
        message = _first_message(getattr(exc, 'detail', None)) or str(exc)

    code = STATUS_CODES.get(response.status_code, 'ERROR')
    fields = None
    detail = getattr(exc, 'detail', None)
    if isinstance(detail, dict) and response.status_code == 400:
        fields = {
            key: [str(item) for item in (value if isinstance(value, list) else [value])]
            for key, value in detail.items()
        }

    payload = {'error': {'code': code, 'message': message}}
    if fields:
        payload['error']['fields'] = fields
    response.data = payload
    return response
