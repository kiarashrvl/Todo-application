from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as starletteHTTPException

from database import Base, engine
from routers import todos, users

app = FastAPI()

Base.metadata.create_all(bind=engine)

app.include_router(router=users.router, prefix='/api/users', tags=['users'])
app.include_router(router=todos.router, prefix='/api/todos', tags=['todos'])


@app.exception_handler(starletteHTTPException)
def general_exception_handler(request: Request, exception: starletteHTTPException):

    message = (exception.detail if exception.detail else 'An error occurred. Please check your request and try again.')

    if request.url.path.startswith('/api'):
        return JSONResponse(status_code=exception.status_code, content={'detail': message})


@app.exception_handler(RequestValidationError)
def validation_exception_handler(request: Request, exception: RequestValidationError):

    if request.url.path.startswith('/api'):
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={'detail': exception.errors()} )