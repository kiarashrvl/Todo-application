from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    status,
)
from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import (
    CurrentUser,
    create_access_token,
    generate_reset_token,
    hash_password,
    hash_reset_token,
    login_credentials,
    verify_password,
)
from config import settings
from database import get_db
from email_utils import send_password_reset_email
from schema import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginCredentials,
    PaginatedTodosResponse,
    ResetPasswordRequest,
    TodoResponse,
    Token,
    UserCreate,
    UserPrivate,
    UserPublic,
    UserUpdate,
)

router = APIRouter()


def _integrity_error_detail(error: IntegrityError) -> str:
    constraint = getattr(
        getattr(error.orig, 'diag', None),
        'constraint_name',
        ''
    ) or ''
    error_text = f"{constraint} {error.orig}".lower()

    if 'email' in error_text:
        return 'Email already exist.'
    if 'username' in error_text:
        return 'Username already exist.'
    return 'Email or username already exist.'


async def commit(db: AsyncSession) -> None:
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def commit_user_write(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_integrity_error_detail(error)
        ) from error
    except Exception:
        await db.rollback()
        raise



@router.post('', status_code=status.HTTP_201_CREATED, response_model=UserPrivate)
async def create_user(
    user: UserCreate, 
    db: Annotated[AsyncSession, Depends(get_db)]
):
    
    result = await db.execute(
        select(models.User)
        .where(func.lower(models.User.email) == user.email.lower())
        .with_for_update()
    )
    existing_email = result.scalars().first()
    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail='Email already exist.'
        )

    result = await db.execute(
        select(models.User)
        .where(func.lower(models.User.username) == user.username.lower())
    )
    existing_user = result.scalars().first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail='Username already exist.'
        )

    new_user = models.User(
        username = user.username,
        email = user.email.lower(),
        hashed_password = hash_password(user.password),
        birth_date = user.birth_date
    )

    db.add(new_user)
    await commit_user_write(db)
    await db.refresh(new_user)

    return new_user


@router.post('/token', response_model=Token)
async def login_for_access_token(
    credentials: Annotated[LoginCredentials, Depends(login_credentials)],
    db: Annotated[AsyncSession, Depends(get_db)]
):

    result = await db.execute(
        select(models.User)
        .where(func.lower(models.User.email) == credentials.username.lower())
    )
    user = result.scalars().first()

    if not user or not verify_password(credentials.password, user.hashed_password): 
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, 
                detail='Incorrect email or password!', 
                headers={'WWW-Authenticate': 'Bearer'}
            )

    access_token_expire = timedelta(minutes= settings.access_token_expire_minutes)
    access_token = create_access_token(
        data= {
            'sub': str(user.id),
            'token_version': user.token_version
        }, 
        expire_delta= access_token_expire)
    return Token(access_token= access_token, token_type='Bearer')


@router.get('/me', response_model=UserPrivate)
async def get_current_user(current_user: CurrentUser):

    return current_user


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    request_data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)]
):
    result = await db.execute(
        select(models.User)
        .where(func.lower(models.User.email) == request_data.email.lower())
        .with_for_update()
    )
    user = result.scalars().first()

    if user:
        await db.execute(
            sql_delete(models.PasswordResetToken)
            .where(models.PasswordResetToken.user_id == user.id)
        )

        token = generate_reset_token()
        token_hash = hash_reset_token(token)
        expires_at = datetime.now(UTC) + timedelta(minutes=settings.reset_token_expire_minutes)

        reset_token = models.PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires_at
        )

        db.add(reset_token)

        try:
            await commit(db)
        except IntegrityError as error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not create password reset request.",
            ) from error

        background_tasks.add_task(
            send_password_reset_email,
            to_email=user.email,
            username=user.username,
            token=token
        )

    return {
        "message": "If an account exists with this email, you will receive password reset instructions."
    }


@router.post("/reset-password", status_code=status.HTTP_200_OK)
async def reset_password(
    request_data: ResetPasswordRequest,
    db: Annotated[AsyncSession, Depends(get_db)]
):
    token_hash = hash_reset_token(request_data.token)

    result = await db.execute(
        select(models.PasswordResetToken)
        .where(models.PasswordResetToken.token_hash == token_hash)
        .with_for_update()
    )
    reset_token = result.scalars().first()

    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token."
        )

    expires_at = reset_token.expires_at

    if expires_at.tzinfo is None:
        # Only for legacy/SQLite-naive values; explicitly assume stored UTC.
        expires_at = expires_at.replace(tzinfo=UTC)
    else:
        expires_at = expires_at.astimezone(UTC)

    if expires_at <= datetime.now(UTC):
        await db.delete(reset_token)
        await commit(db)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token."
        )

    result = await db.execute(
        select(models.User)
        .where(models.User.id == reset_token.user_id)
    )
    user = result.scalars().first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token."
        )

    if verify_password(request_data.new_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose a different password from previous one."
        )
    
    user.hashed_password = hash_password(request_data.new_password)
    user.token_version +=1

    await db.execute(
        sql_delete(models.PasswordResetToken)
        .where(models.PasswordResetToken.user_id == user.id)
    )

    try:
        await commit(db)
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not reset password."
        ) from error
    
    return {
        "message": "Password reset successfully. You can now log in with your new password."
    }


@router.patch("/me/password", status_code=status.HTTP_200_OK)
async def change_password(
    password_data: ChangePasswordRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)]
):
    result = await db.execute(
        select(models.User)
        .where(models.User.id == current_user.id)
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    user = result.scalars().one()

    if not verify_password(password_data.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect."
        )

    if verify_password(password_data.new_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose a different password from previous one."
        )
    
    user.hashed_password = hash_password(password_data.new_password)
    user.token_version += 1

    await db.execute(
        sql_delete(models.PasswordResetToken)
        .where(models.PasswordResetToken.user_id == current_user.id)
    )

    try:
        await commit(db)
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not change password."
        ) from error
    
    return {"message": "Password changed successfully"}

    
@router.get('/{user_id}', response_model=UserPublic)
async def get_user(
    user_id : Annotated[int, Path(ge=1,le=2147483647)], 
    db: Annotated[AsyncSession, Depends(get_db)]
):
    result = await db.execute(
        select(models.User)
        .where(models.User.id == user_id)
    )
    user = result.scalars().first()
    if user: 
        return user
    
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, 
        detail='User not found.'
    )

    
@router.patch('/me', response_model=UserPrivate)
async def user_partial_update(
    edited_user: UserUpdate, 
    current_user: CurrentUser, 
    db: Annotated[AsyncSession, Depends(get_db)]
):
    user = current_user

    if edited_user.username is not None and user.username.lower() != edited_user.username.lower():
        result = await db.execute(
            select(models.User)
            .where(func.lower(models.User.username) == edited_user.username.lower())
        )
        existing_username = result.scalars().first()

        if existing_username:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail='Username already exist.'
            )

    if edited_user.email is not None and user.email.lower() != edited_user.email.lower():
        result = await db.execute(
            select(models.User)
            .where(func.lower(models.User.email) == edited_user.email.lower())
        )
        existing_email = result.scalars().first()

        if existing_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail='Email already exist.'
            )

    if edited_user.username is not None:
        user.username = edited_user.username
    if edited_user.email is not None:
        user.email = edited_user.email.lower()
    if edited_user.birth_date is not None:
        user.birth_date = edited_user.birth_date

    await commit_user_write(db)
    await db.refresh(user)

    return user


@router.delete('/me', status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    current_user: CurrentUser, 
    db: Annotated[AsyncSession, Depends(get_db)]
):
    await db.delete(current_user)
    await commit(db)


@router.get('/{user_id}/todos', response_model=PaginatedTodosResponse)
async def get_user_todos(
    user_id: Annotated[int, Path(ge=1, le=2147483647)], 
    db: Annotated[AsyncSession, Depends(get_db)], 
    skip: Annotated[int, Query(ge=0, le=2147483647)] = 0, 
    limit: Annotated[int, Query(ge=1, le=25)] = settings.todos_per_page, 
    sort: Annotated[Literal['date', 'priority', 'state'], Query()] = 'date', 
    order: Annotated[Literal['asc', 'desc'], Query()] = 'desc'
):

    result = await db.execute(
        select(models.User)
        .where(models.User.id == user_id)
    )
    user = result.scalars().first()

    if not user: 
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail='User not found.'
        )

    count_result = await db.execute(
        select(func.count())
        .select_from(models.Todo)
        .where(models.Todo.user_id == user_id)
    )
    total = count_result.scalar() or 0

    sort_methods = {
        'date': models.Todo.date_deployed,
        'priority': models.Todo.priority,
        'state': models.Todo.completed
    }
    sort_method = sort_methods[sort]
    sort_expression = sort_method.desc() if order == 'desc' else sort_method.asc()

    result = await db.execute(
        select(models.Todo)
        .options(selectinload(models.Todo.author))
        .where(models.Todo.user_id == user_id)
        .order_by(sort_expression, models.Todo.id.asc())
        .offset(skip)
        .limit(limit)
    )
    todos = result.scalars().all()

    return PaginatedTodosResponse(
        todos= [TodoResponse.model_validate(todo) for todo in todos],
        total= total,
        limit= limit,
        skip= skip,
        sort= sort,
        order= order,
        has_more= skip + len(todos) < total
    )