import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.exceptions import RequestValidationError
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pwdlib import PasswordHash
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import models
from config import settings
from database import get_db
from schema import LoginCredentials

password_hash = PasswordHash.recommended()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl= '/api/users/token', auto_error=False)


async def login_credentials(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> LoginCredentials:
    try:
        return LoginCredentials(
            username=form_data.username,
            password=form_data.password,
        )
    except ValidationError as error:
        errors = []
        for validation_error in error.errors(include_url=False):
            validation_error = dict(validation_error)
            validation_error['loc'] = ('body', *validation_error['loc'])
            ctx = validation_error.get('ctx')
            if ctx and 'error' in ctx:
                ctx['error'] = str(ctx['error'])
            errors.append(validation_error)
        raise RequestValidationError(errors) from error



def hash_password(password: str) -> str:
    return password_hash.hash(password)

def verify_password(plain_password: str, hashed_password) -> bool:
    return password_hash.verify(plain_password, hashed_password)


def generate_reset_token() -> str:
    return secrets.token_urlsafe(32)

def hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(data: dict, expire_delta: timedelta | None = None) -> str:
    to_encode = data.copy()

    if expire_delta:
        expire = datetime.now(UTC) + expire_delta
    else:
        expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)

    to_encode.update({
        'exp': expire,
        'iat': datetime.now(UTC)
        })
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.secret_key.get_secret_value(),
        algorithm= settings.algorithm
    )
    return encoded_jwt

def verify_access_token(token: str) -> dict[str, object] | None:
    try: 
        payload = jwt.decode(token, 
                             settings.secret_key.get_secret_value(),
                             algorithms= settings.algorithm,
                             options= {'require': ['sub', 'exp', 'iat', 'token_version']}
                            )
    except jwt.InvalidTokenError:
        return None
    else:
        return {
            'sub': payload.get('sub'),
            'token_version': payload.get('token_version')
        }


async def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], db: Annotated[AsyncSession, Depends(get_db)]) -> models.User:

        if token is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
                )

        payload = verify_access_token(token)
        if payload is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, 
                detail='Invalid or expire token.', 
                headers= {'WWW-Authenticate': 'Bearer'}
                )
        payload_sub = payload['sub']

        if (
            not isinstance(payload_sub, str)
            or not payload_sub.isascii()
            or not payload_sub.isdigit()
            or len(payload_sub) > 10
        ):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid or expire token.', headers= {'WWW-Authenticate': 'Bearer'})
        user_id = int(payload_sub)
        if payload_sub != str(user_id) or not 1 <= user_id <= 2147483647:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid or expire token.', headers= {'WWW-Authenticate': 'Bearer'})

        result = await db.execute(select(models.User).where(models.User.id == user_id))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,detail='User not found.',headers={'WWW-Authenticate': 'Bearer'})

        token_version = payload['token_version']
        if (
            not isinstance(token_version, int)
            or isinstance(token_version, bool)
            or token_version != user.token_version
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expire token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return user

CurrentUser = Annotated[models.User, Depends(get_current_user)]