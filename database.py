from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

SQLALCHEMY_DATABASE_URL = 'sqlite:///./todosApp.db'

engine = create_engine(url= SQLALCHEMY_DATABASE_URL, connect_args={'check_same_thread':False})

LocalSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    with LocalSession() as session :
        yield session