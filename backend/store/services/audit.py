"""Audit logging helper for CRM mutations.

Only field *names* and non-sensitive summaries are recorded — never passwords,
tokens or full request bodies.
"""
from ..models import AuditLog


def get_client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        candidate = forwarded.split(',')[0].strip()
    else:
        candidate = request.META.get('REMOTE_ADDR')
    return candidate or None


def log_action(request, action, model_name='', object_id='', changes=None):
    user = getattr(request, 'user', None)
    if not getattr(user, 'is_authenticated', False):
        user = None
    try:
        return AuditLog.objects.create(
            user=user,
            action=action,
            model_name=model_name,
            object_id=str(object_id or ''),
            changes=changes or {},
            ip_address=get_client_ip(request),
        )
    except Exception:
        # Audit failures must never break the business action.
        return None
