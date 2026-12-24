from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import (
    CurrentUser,
    create_access_token,
    hash_password,
    login_credentials,
    verify_password,
)
from config import settings
from database import get_db
from schema import (
    LoginCredentials,
    PaginatedTodosResponse,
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
        '',
    ) or ''
    error_text = f"{constraint} {error.orig}".lower()

    if 'email' in error_text:
        return 'Email already exist.'
    if 'username' in error_text:
        return 'Username already exist.'
    return 'Email or username already exist.'


@router.post('', status_code=status.HTTP_201_CREATED, response_model=UserPrivate)
async def create_user(user: UserCreate, db: Annotated[AsyncSession, Depends(get_db)]):
    
    result = await db.execute(select(models.User).where(func.lower(models.User.email) == user.email.lower()))
    existing_email = result.scalars().first()
    if existing_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Email already exist.')

    result = await db.execute(select(models.User).where(func.lower(models.User.username) == user.username.lower()))
    existing_user = result.scalars().first()
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Username already exist.')

    new_user = models.User(
        username = user.username,
        email = user.email.lower(),
        hashed_password = hash_password(user.password),
        birth_date = user.birth_date,
    )
    db.add(new_user)
    try:
        await db.commit()
        await db.refresh(new_user)
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_integrity_error_detail(error)
        ) from error

    return new_user


@router.post('/token', response_model=Token)
async def login_for_access_token(
    credentials: Annotated[LoginCredentials, Depends(login_credentials)],
    db: Annotated[AsyncSession, Depends(get_db)],
):

    result = await db.execute(select(models.User).where(func.lower(models.User.email) == credentials.username.lower()))
    user = result.scalars().first()
    if not user or not verify_password(credentials.password, user.hashed_password): 
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Incorrect email or password!', headers={'WWW-Authenticate': 'Bearer'})

    access_token_expire = timedelta(minutes= settings.access_token_expire_minutes)
    access_token = create_access_token(data= {'sub': str(user.id)}, expire_delta= access_token_expire)
    return Token(access_token= access_token, token_type='Bearer')


@router.get('/me', response_model=UserPrivate)
async def get_current_user(current_user: CurrentUser):

    return current_user


@router.get('/{user_id}', response_model=UserPublic)
async def get_user(user_id : Annotated[int, Path(ge=1,le=2147483647)], db: Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if user: 
        return user
    
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found.')

    
@router.patch('/me', response_model=UserPrivate)
async def user_partial_update(edited_user: UserUpdate, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):

    user = current_user

    if edited_user.username is not None and user.username.lower() != edited_user.username.lower():
        result = await db.execute(select(models.User).where(func.lower(models.User.username) == edited_user.username.lower()))
        existing_username = result.scalars().first()
        if existing_username:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Username already exist.')

    if edited_user.email is not None and user.email.lower() != edited_user.email.lower():
        result = await db.execute(select(models.User).where(func.lower(models.User.email) == edited_user.email.lower()))
        existing_email = result.scalars().first()
        if existing_email:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Email already exist.')

    if edited_user.username is not None:
        user.username = edited_user.username
    if edited_user.email is not None:
        user.email = edited_user.email.lower()
    if edited_user.birth_date is not None:
        user.birth_date = edited_user.birth_date

    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_integrity_error_detail(error)
        ) from error
    return user


@router.delete('/me', status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    await db.delete(current_user)
    await db.commit()


@router.get('/{user_id}/todos', response_model=PaginatedTodosResponse)
async def get_user_todos(
    user_id: Annotated[int, Path(ge=1, le=2147483647)], 
    db: Annotated[AsyncSession, Depends(get_db)], 
    skip: Annotated[int, Query(ge=0, le=2147483647)] = 0, 
    limit: Annotated[int, Query(ge=1, le=25)] = settings.todos_per_page, 
    sort: Annotated[Literal['date', 'priority', 'state'], Query()] = 'date', 
    order: Annotated[Literal['asc', 'desc'], Query()] = 'desc'
):

    result = await db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if not user: 
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found.')

    count_result = await db.execute(select(func.count()).select_from(models.Todo).where(models.Todo.user_id == user_id))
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
        .order_by(sort_expression)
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