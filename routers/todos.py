from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import CurrentUser
from config import settings
from database import get_db
from schema import PaginatedTodosResponse, TodoCreate, TodoResponse, TodoUpdate

router = APIRouter()


@router.get('', response_model=PaginatedTodosResponse)
async def list_todos(
    current_user: CurrentUser, 
    db: Annotated[AsyncSession, Depends(get_db)],
    skip: Annotated[int, Query(ge=0, le=2147483647)] = 0,
    limit: Annotated[int, Query(ge=1, le=25)] = settings.todos_per_page,
    sort: Annotated[Literal["date", "priority", "state"], Query()] = 'date',
    order: Annotated[Literal['desc', 'asc'], Query()] = 'desc'
):

    count_result = await db.execute(select(func.count()).select_from(models.Todo).where(models.Todo.user_id == current_user.id))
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
        .where(models.Todo.user_id == current_user.id)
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


@router.post('', status_code=status.HTTP_201_CREATED)
async def create_todo(todo: TodoCreate, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):

    new_todo = models.Todo(
        title = todo.title,
        description = todo.description,
        completed = todo.completed,
        priority = todo.priority,
        user_id = current_user.id
    )
    db.add(new_todo)
    await db.commit()
    await db.refresh(new_todo, attribute_names=['author'])

    return new_todo


@router.get('/{todo_id}', response_model=TodoResponse)
async def get_todo(todo_id: int, db: Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(models.Todo).options(selectinload(models.Todo.author)).where(models.Todo.id == todo_id))
    todo = result.scalars().first()
    if todo:
        return todo
    
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Todo not found')


@router.patch('/{todo_id}', response_model=TodoResponse)
async def update_todo(todo_id: int, edited_todo: TodoUpdate, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(models.Todo).where(models.Todo.id == todo_id))
    todo = result.scalars().first()
    if not todo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Todo not found')

    if todo.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Not authorized to update this todo')

    updated_todo = edited_todo.model_dump(exclude_unset=True)
    for key, value in updated_todo.items():
        setattr(todo, key, value)
    await db.commit()
    await db.refresh(todo, attribute_names=['author'])
    return todo


@router.delete('/{todo_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(todo_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(models.Todo).where(models.Todo.id == todo_id))
    todo = result.scalars().first()
    if not todo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Todo not found')

    if todo.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Not authorized to delete this todo')

    await db.delete(todo)
    await db.commit()