import pytest
from httpx import AsyncClient

from tests.conftest import auth_header, create_test_user, login_test_user


@pytest.mark.anyio
async def test_create_user_success(client: AsyncClient):
    response = await client.post(
        '/api/users',
        json={
            'username': 'NewUser',
            'password': 'newUserPass123',
            'email': 'newUser@example.com',
            'birth_date': '2000-01-01'
        }
    )

    assert response.status_code == 201
    data = response.json()
    assert data['email'] == 'newuser@example.com'
    assert data['username'] == 'NewUser'
    assert 'id' in data
    assert 'role' in data


@pytest.mark.anyio
async def test_create_user_existing_email_username(client: AsyncClient):
    await create_test_user(client=client, username='testUser1',email='testUser1@example.com')

    response = await client.post(
        '/api/users',
        json={
            'username': 'testUser2',
            'password': 'testUserPass123',
            'email': 'testUser1@example.com',
            'birth_date': '2000-01-01'
        }
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Email already exist.'

    response = await client.post(
            '/api/users',
            json={
                'username': 'testUser1',
                'password': 'testUserPass123',
                'email': 'testUser2@example.com',
                'birth_date': '2000-01-01'
            }
        )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Username already exist.'


@pytest.mark.anyio
async def test_login_for_access_token_success(client: AsyncClient):
    await create_test_user(client, username='newUser', email='newUser@example.com', password='newUserPass123')

    response = await client.post(
        '/api/users/token',
        data={
            'username': 'newUser@example.com',
            'password': 'newUserPass123'

        }
    )

    assert response.status_code == 200
    data = response.json()
    assert 'access_token' in data
    assert data['token_type'] == 'Bearer'


@pytest.mark.anyio
async def test_login_error_username_password(client: AsyncClient):
    await create_test_user(client, username='newUser', email='newUser@example.com', password='newUserPass123')

    response = await client.post(
            '/api/users/token',
            data={
                'username': 'wrongEmail@example.com',
                'password': 'newUserPass123'
    
            }
        )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Incorrect email or password!'

    response = await client.post(
            '/api/users/token',
            data={
                'username': 'newUser@example.com',
                'password': 'wrongPass123'
    
            }
        )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Incorrect email or password!'


@pytest.mark.anyio
async def test_get_current_user_success(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_test_user(client)

    response = await client.get(
        '/api/users/me',
        headers= auth_header(token)
    )

    assert response.status_code == 200
    data = response.json()
    assert data['email'] == user['email']
    assert data['username'] == user['username']
    assert data['id'] == user['id']
    assert data['role'] == user['role']

