from fastapi import FastAPI

from database import Base, engine
from routers import todos

app = FastAPI()

Base.metadata.create_all(bind=engine)

app.include_router(router=todos.router, prefix='/api/todos', tags=['todos'])
