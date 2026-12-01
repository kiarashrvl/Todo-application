from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

SQLALCHEMY_DATABASE_URL = 'sqlite+aiosqlite:///./todosApp.db'

engine = create_async_engine(url= SQLALCHEMY_DATABASE_URL, connect_args={'check_same_thread':False})

AsyncLocalSession = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def get_db():
    async with AsyncLocalSession() as session :
        yield session