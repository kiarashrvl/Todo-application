from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
from database import get_db
from schema import TodoResponse, UserCreate, UserPrivate, UserPublic, UserUpdate

router = APIRouter()


@router.post('', status_code=status.HTTP_201_CREATED, response_model=UserPrivate)
def create_user(user: UserCreate, db: Annotated[Session, Depends(get_db)]):
    
    result = db.execute(select(models.User).where(func.lower(models.User.email) == user.email.lower()))
    existing_email = result.scalars().first()
    if existing_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Email already exist')

    result = db.execute(select(models.User).where(func.lower(models.User.username) == user.username.lower()))
    existing_user = result.scalars().first()
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Username already exist.')

    new_user = models.User(
        username = user.username,
        email = user.email.lower(),
        hashed_password = user.password,
        birth_date = user.birth_date,
        role = user.role
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@router.get('/{user_id}', response_model=UserPublic)
def get_user(user_id : int, db: Annotated[Session, Depends(get_db)]):

    result = db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if user: 
        return user
    
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found')

    

@router.patch('/{user_id}', response_model=UserPrivate)
def user_update_partial(user_id: int, data: UserUpdate, db: Annotated[Session, Depends(get_db)]):

    result = db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if not user: 
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found')

    if data.username is not None and user.username.lower() != data.username.lower():
        result = db.execute(select(models.User).where(func.lower(models.User.username) == data.username.lower()))
        existing_username = result.scalars().first()
        if existing_username:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Username already exist')

    if data.email is not None and user.email.lower() != data.email.lower():
        result = db.execute(select(models.User).where(func.lower(models.User.email) == data.email.lower()))
        existing_email = result.scalars().first()
        if existing_email:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Email already exist')

    if data.username is not None:
        user.username = data.username
    if data.email is not None:
        user.email = data.email.lower()
    if data.birth_date is not None:
        user.birth_date = data.birth_date
    if data.role is not None:
        user.role = data.role.lower()

    db.commit()
    db.refresh(user)
    return user


@router.delete('/{user_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: Annotated[Session, Depends(get_db)]):

    result = db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found')

    db.delete(user)
    db.commit()


@router.get('/{user_id}/todos', response_model=list[TodoResponse])
def get_user_todos(user_id: int, db: Annotated[Session, Depends(get_db)]):

    result = db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if not user: 
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found')

    result = db.execute(select(models.Todo).where(models.Todo.user_id == user.id).order_by(models.Todo.date_deployed.desc()))
    todos = result.scalars().all()
    return todos
