from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException

import models
from database import Base, engine, get_db
from routers import todos, users
from schema import TodoResponse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()

app = FastAPI(lifespan= lifespan)

app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory='templates')

app.include_router(router=users.router, prefix='/api/users', tags=['users'])
app.include_router(router=todos.router, prefix='/api/todos', tags=['todos'])


@app.get('/{user_id}/todos', include_in_schema=False)
async def home_page(request: Request, user_id: int, db: Annotated[AsyncSession, Depends(get_db)]):

    result = await db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if not user: 
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found')

    result = await db.execute(select(models.Todo).options(selectinload(models.Todo.author)).where(models.Todo.user_id == user.id).order_by(models.Todo.date_deployed.desc()))
    todos = result.scalars().all()
    return templates.TemplateResponse(request, 'home.html', {'todos': todos})


@app.get('/login', include_in_schema=False)
async def login_page(request: Request):
    return templates.TemplateResponse(request, 'login.html', {'title': 'Login'})

@app.get('/register', include_in_schema=False)
async def register_page(request: Request): 
    return templates.TemplateResponse(request, 'register.html', {'title': 'Register'})


@app.exception_handler(StarletteHTTPException)
async def general_http_exception_handler(request: Request, exception: StarletteHTTPException):

    if request.url.path.startswith('/api'):
        return await http_exception_handler(request, exception)
    
    message = (exception.detail if exception.detail else 'An error occurred. Please check your request and try again.')
    return templates.TemplateResponse(request, 'error.html', {'status_code': exception.status_code, 'title': exception.status_code, 'message': message}, status_code= exception.status_code)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exception: RequestValidationError):

    if request.url.path.startswith('/api'):
        return await request_validation_exception_handler(request, exception)

    return templates.TemplateResponse(request, 'error.html', {'status_code': status.HTTP_422_UNPROCESSABLE_CONTENT, 'title':status.HTTP_422_UNPROCESSABLE_CONTENT, 'message': 'Invalid request. Please check your input and try again.'})
    