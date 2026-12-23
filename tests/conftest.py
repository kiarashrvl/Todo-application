import asyncio
import os
from collections.abc import AsyncGenerator

os.environ['DATABASE_URL'] = 'postgresql+psycopg://postgres:67a.r2352@localhost:5433/test_todo'
os.environ['SECRET_KEY'] = 'random_secret_key_for_testing_only'

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from database import Base, get_db
from main import app

pytest_plugins = ['anyio']


@pytest.hookimpl
def pytest_asyncio_loop_factories(config, item):
    return {
        'selector': lambda: asyncio.SelectorEventLoop()
    }


@pytest.fixture(scope='session')
def anyio_backend():
    if os.name == 'nt':
        return 'asyncio', {
            'loop_factory': lambda: asyncio.SelectorEventLoop()
        }
    return 'asyncio'


@pytest.fixture(scope='session')
def test_engine():
    engine = create_async_engine(
        url= os.environ['DATABASE_URL'],
        poolclass= NullPool
    )
    return engine


@pytest_asyncio.fixture(scope='session', loop_scope='session')
async def setup_database(test_engine):
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await test_engine.dispose()


@pytest.fixture
async def db_session(
    test_engine,
    setup_database
) -> AsyncGenerator[AsyncSession]:
    conn = await test_engine.connect()
    trans = await conn.begin()

    test_async_session = async_sessionmaker(
        bind=conn,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode='create_savepoint'
    )

    async with test_async_session() as session:
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()
            await conn.close()


@pytest.fixture
async def client(
    db_session: AsyncSession
) -> AsyncGenerator[AsyncClient]:

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url='http://test'
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


async def create_test_user(
        client:AsyncClient,
        username: str = 'TestUser',
        email: str = 'testuser@example.com',
        password: str = 'testpass123',
        birth_date: str = '2000-01-01'
) -> dict:
    response = await client.post(
        '/api/users',
        json={
            'username' : username,
            'password' : password,
            'email' : email,
            'birth_date': birth_date
        }
    )

    assert response.status_code == 201 , f"Failed to create user: {response.text}"
    return response.json()


async def login_test_user(
        client:AsyncClient,
        email: str = 'testuser@example.com',
        password: str = 'testpass123'
) -> str:
    response = await client.post(
        '/api/users/token',
        data={
            'password' : password,
            'username' : email
        }
    )

    assert response.status_code == 200, f"Failed to login user: {response.text}"
    return response.json()['access_token']


async def create_test_todo(
        client: AsyncClient,
        token: str,
        title: str = 'test todo title',
        description: str = 'description for test todo',
        priority: int = 3,
        completed: bool = False
) -> dict:
    response = await client.post(
        '/api/todos',
        headers= {'Authorization': f'Bearer {token}'},
        json= {
            'title': title,
            'description': description,
            'priority': priority,
            'completed': completed
        }
    )
    assert response.status_code == 201 , f"Failed to create todo: {response.text}"
    return response.json()


def auth_header(token):
    return {'Authorization': f'Bearer {token}'}