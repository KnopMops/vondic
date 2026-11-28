from typing import Optional
from fastapi import Depends, Header, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.models.user import User
from app.services.auth.auth_service import OAUTH_ACCESS_TOKEN_PREFIX, AuthService
from app.services.users.user_service import UserService

security_bearer = HTTPBearer(auto_error=False)


# 1. DB Dependency Alias
async def get_async_db() -> AsyncSession:
    async for session in get_async_session():
        yield session


# 2. Token Extraction Dependency
async def get_token_from_request(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
) -> Optional[str]:
    # 1. Header: Authorization: Bearer <token>
    if credentials and credentials.credentials:
        return credentials.credentials.strip()

    # 2. Query param: access_token
    token = request.query_params.get("access_token")
    if token:
        return token.strip()

    # 3. Cookie: access_token
    token = request.cookies.get("access_token")
    if token:
        return token.strip()

    # 4. JSON body if available
    try:
        body = await request.json()
        if isinstance(body, dict) and body.get("access_token"):
            return str(body["access_token"]).strip()
    except Exception:
        pass

    return None


# 3. Current User Dependency: сессия устройства или API-ключ разработчика.
#
# По API-ключу доступен весь /api/v1, /api/v2 и /api/public, кроме управления самим
# аккаунтом: утёкший ключ не должен позволять сменить пароль, завершить сессии,
# перевыпустить ключ, удалить аккаунт или тратить деньги.
API_KEY_FORBIDDEN_PREFIXES = (
    "/api/v1/auth/",
    "/api/v1/users/buy-premium",
    "/api/v1/users/gift-premium",
    "/api/v1/users/delete",
    "/api/v1/users/admin",
    "/api/public/v1/account/api-key",
    "/api/public/v1/account/developer",
)
API_KEY_ALLOWED_EXCEPTIONS = ("/api/v1/auth/me",)


def _api_key_forbidden(request: Request) -> bool:
    path = request.scope.get("path") or request.url.path
    if path in API_KEY_ALLOWED_EXCEPTIONS:
        return False
    if request.method == "DELETE" and path.rstrip("/") == "/api/v1/users":
        return True
    return any(path.startswith(p) for p in API_KEY_FORBIDDEN_PREFIXES)


def _check_user_state(user: User) -> User:
    if hasattr(user, "check_and_clean_expired_premium"):
        user.check_and_clean_expired_premium()

    if getattr(user, "is_blocked", 0):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Аккаунт заблокирован администратором",
        )

    if getattr(user, "is_blocked_system", 0):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Аккаунт временно заблокирован системой безопасности",
        )
    return user


async def get_current_user(
    request: Request,
    token: Optional[str] = Depends(get_token_from_request),
    x_api_key: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_async_db),
) -> User:
    api_key = (x_api_key or "").strip()
    if not token and not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация: токен сессии или заголовок X-API-Key",
        )

    error = None
    if token:
        user, error = AuthService.get_user_by_token(token)
        if user:
            # OAuth-токен стороннего приложения ограничен так же, как API-ключ.
            is_oauth = token.startswith(OAUTH_ACCESS_TOKEN_PREFIX)
            if is_oauth and _api_key_forbidden(request):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Это действие недоступно стороннему приложению",
                )
            request.state.auth_method = "oauth" if is_oauth else "session"
            return _check_user_state(user)
        if error == "User is blocked":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Аккаунт заблокирован")

    # `Authorization: Bearer <api_key>` тоже допустим (так написано в документации API).
    candidate_key = api_key or token
    if candidate_key:
        user = UserService.get_user_by_api_key(candidate_key)
        if user:
            if _api_key_forbidden(request):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Это действие недоступно по API-ключу — выполните его из приложения",
                )
            request.state.auth_method = "api_key"
            return _check_user_state(user)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Недействительный или истёкший токен / API-ключ",
    )


# 4. Optional Current User Dependency
async def get_optional_current_user(
    request: Request,
    token: Optional[str] = Depends(get_token_from_request),
    x_api_key: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_async_db),
) -> Optional[User]:
    if not token and not x_api_key:
        return None
    try:
        return await get_current_user(request=request, token=token, x_api_key=x_api_key, db=db)
    except HTTPException:
        return None


# 5. Current Admin User Dependency
async def get_current_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    role_str = str(getattr(current_user, "role", "") or "").lower()
    if role_str not in ("admin", "superadmin", "owner", "support"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required",
        )
    return current_user


# 6. Pagination Parameters Dependency Class
class PaginationParams:
    def __init__(
        self,
        page: int = Query(1, ge=1, description="Page number starting from 1"),
        per_page: int = Query(20, ge=1, le=100, description="Items per page (max 100)"),
    ):
        self.page = page
        self.per_page = per_page
        self.offset = (page - 1) * per_page


# 7. Bot Token Dependency
async def get_bot_token(
    authorization: Optional[str] = Header(None),
    x_bot_token: Optional[str] = Header(None),
) -> Optional[str]:
    if authorization and authorization.startswith("Bot "):
        return authorization.replace("Bot ", "", 1).strip()
    if x_bot_token:
        return x_bot_token.strip()
    return None
