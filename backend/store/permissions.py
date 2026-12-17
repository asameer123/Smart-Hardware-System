"""Role-based permissions.

Roles live on User.role (and are intended to be kept in sync with Django Groups).
Permissions are enforced on the backend; hiding UI is not a security control.
"""
from rest_framework.permissions import BasePermission


class Role:
    CUSTOMER = 'customer'
    OWNER = 'owner'
    STORE_ADMIN = 'store_admin'
    STORE_MANAGER = 'store_manager'
    PRODUCT_MANAGER = 'product_manager'
    INVENTORY_MANAGER = 'inventory_manager'
    SALES_MANAGER = 'sales_manager'
    ACCOUNTANT = 'accountant'
    SUPPORT = 'support'

    STAFF_ROLES = (
        OWNER, STORE_ADMIN, STORE_MANAGER, PRODUCT_MANAGER,
        INVENTORY_MANAGER, SALES_MANAGER, ACCOUNTANT, SUPPORT,
    )

    CHOICES = [(CUSTOMER, 'Customer')] + [(role, role.replace('_', ' ').title()) for role in STAFF_ROLES]


class IsCRMStaff(BasePermission):
    """Any authenticated active user with a staff role."""
    message = 'You do not have access to the staff portal.'

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active
            and (user.role in Role.STAFF_ROLES or user.is_superuser)
        )


class HasCRMRole(BasePermission):
    """Require one of ``view.allowed_roles`` (Owner/superuser always allowed).

    Unsafe methods (POST/PUT/PATCH/DELETE) additionally check
    ``view.write_roles`` when the view defines it.
    """
    message = 'You do not have permission to perform this action.'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        if user.is_superuser or getattr(user, 'role', None) == Role.OWNER:
            return True
        allowed = getattr(view, 'allowed_roles', None)
        if allowed is None:
            allowed = Role.STAFF_ROLES
        method = getattr(request, 'method', 'GET')
        if method not in ('GET', 'HEAD', 'OPTIONS'):
            write_roles = getattr(view, 'write_roles', None)
            if write_roles is not None:
                allowed = write_roles
        return getattr(user, 'role', None) in allowed


class IsOwnerOrReadOnly(BasePermission):
    """Object-level: only the owner (or staff) may modify."""

    def has_object_permission(self, request, view, obj):
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser or getattr(user, 'role', None) in Role.STAFF_ROLES:
            return True
        return getattr(obj, 'user_id', None) == user.id
