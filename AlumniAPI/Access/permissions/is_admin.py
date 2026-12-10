# Content/permissions/is_admin.py
from rest_framework.permissions import BasePermission


class isAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)
