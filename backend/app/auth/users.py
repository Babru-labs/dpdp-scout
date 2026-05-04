"""FastAPIUsers instance + the auth dependencies imported by routers.

`current_user`             — required, active user; raises 401 if not authenticated
`current_superuser`        — required, active superuser; raises 401/403
`optional_current_user`    — returns None for unauthenticated requests
"""
import uuid

from fastapi_users import FastAPIUsers

from app.auth.backend import auth_backend
from app.auth.manager import get_user_manager
from app.models.user import User

fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [auth_backend],
)

current_user = fastapi_users.current_user(active=True)
current_superuser = fastapi_users.current_user(active=True, superuser=True)
optional_current_user = fastapi_users.current_user(active=True, optional=True)
