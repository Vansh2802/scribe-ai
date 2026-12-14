"""Account endpoints and the `current_user` dependency.

How a request is linked to a user:
  1. POST /auth/register or /auth/login checks the password and returns a
     signed token (JWT). The token is also stored in an httpOnly cookie, so the
     browser sends it with every request (even <img> tags) and page scripts
     can't read it.
  2. Every protected endpoint depends on `current_user`, which reads the token
     from the "Authorization: Bearer ..." header or from the cookie, checks the
     signature and loads the user from MongoDB. No valid token -> 401.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import config
from app.core import db, security
from app.models.schemas import AuthResult, Credentials, Registration, UserOut

router = APIRouter()
_bearer = HTTPBearer(auto_error=False)  # adds the "Authorize" button to /docs


def _user_out(user: dict) -> UserOut:
    return UserOut(id=str(user["_id"]), email=user["email"], created_at=user["created_at"])


def current_user(request: Request,
                 bearer: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    """The logged-in user (a MongoDB document). Raises 401 if not logged in."""
    token = bearer.credentials if bearer else request.cookies.get(config.AUTH_COOKIE)
    user_id = security.read_token(token) if token else None
    user = db.find_user_by_id(user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "Please log in.", headers={"WWW-Authenticate": "Bearer"})
    return user


def _logged_in(response: Response, user: dict) -> AuthResult:
    """Create a token for this user, set it as a cookie and return it."""
    token = security.create_token(str(user["_id"]))
    response.set_cookie(config.AUTH_COOKIE, token, max_age=config.TOKEN_DAYS * 24 * 3600,
                        httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return AuthResult(user=_user_out(user), access_token=token)


@router.post("/auth/register", response_model=AuthResult, status_code=201)
async def register(body: Registration, response: Response) -> AuthResult:
    """Create an account and log in straight away."""
    password_hash = await run_in_threadpool(security.hash_password, body.password)  # bcrypt is slow on purpose
    try:
        user = await run_in_threadpool(db.create_user, body.email, password_hash)
    except db.EmailTakenError:
        raise HTTPException(409, "An account with this email already exists. Log in instead.")
    return _logged_in(response, user)


@router.post("/auth/login", response_model=AuthResult)
async def login(body: Credentials, response: Response) -> AuthResult:
    """Check email + password and log in."""
    user = await run_in_threadpool(db.find_user_by_email, body.email)
    ok = user is not None and await run_in_threadpool(security.verify_password, body.password,
                                                      user["password_hash"])
    if not ok:  # same message either way, so nobody can probe which emails exist
        raise HTTPException(401, "Wrong email or password.")
    return _logged_in(response, user)


@router.post("/auth/logout", status_code=204)
def logout(response: Response) -> None:
    """Forget the login cookie in this browser."""
    response.delete_cookie(config.AUTH_COOKIE, httponly=True, samesite="lax", secure=config.COOKIE_SECURE)


@router.get("/auth/me", response_model=UserOut)
def me(user: dict = Depends(current_user)) -> UserOut:
    """Who is logged in."""
    return _user_out(user)
