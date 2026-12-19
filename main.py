from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import engine
from routers import todos, users


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await engine.dispose()

app = FastAPI(lifespan= lifespan)

app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory='templates')

app.include_router(router=users.router, prefix='/api/users', tags=['users'])
app.include_router(router=todos.router, prefix='/api/todos', tags=['todos'])


@app.get('/', include_in_schema=False)
@app.get('/todos', include_in_schema=False, name='user_todos')
async def user_todos(request: Request):
    return templates.TemplateResponse(request, 'todos.html')

@app.get('/login', include_in_schema=False)
async def login_page(request: Request):
    return templates.TemplateResponse(request, 'login.html', {'title': 'Login'})

@app.get('/register', include_in_schema=False)
async def register_page(request: Request): 
    return templates.TemplateResponse(request, 'register.html', {'title': 'Register'})

@app.get('/profile', include_in_schema=False)
async def profile_page(request: Request):
    return templates.TemplateResponse(request, 'profile.html', {'title': 'Profile'})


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
    