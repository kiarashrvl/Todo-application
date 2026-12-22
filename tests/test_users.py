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
            'email': 'NEWUSER@example.com',
            'birth_date': '2000-01-01'
        }
    )

    assert response.status_code == 201
    data = response.json()
    assert data['email'] == 'newuser@example.com'
    assert data['username'] == 'NewUser'
    assert 'id' in data
    assert 'password' not in data
    assert 'hashed_password' not in data

    response = await client.post(
        '/api/users/token',
        data={
            'password' : 'newUserPass123',
            'username' : 'newUSER@example.com'
        }
    )

    assert response.status_code == 200
    assert 'access_token' in response.json()


@pytest.mark.anyio
async def test_create_user_existing_email_username(client: AsyncClient):
    await create_test_user(client=client, username='testUser1',email='testUser1@example.com')

    response = await client.post(
        '/api/users',
        json={
            'username': 'testUser2',
            'password': 'testUserPass123',
            'email': 'TeStUsEr1@ExAmPlE.CoM',
            'birth_date': '2000-01-01'
        }
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Email already exist.'

    response = await client.post(
            '/api/users',
            json={
                'username': 'tEsTuSeR1',
                'password': 'testUserPass123',
                'email': 'testUser2@example.com',
                'birth_date': '2000-01-01'
            }
        )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Username already exist.'


@pytest.mark.anyio
async def test_create_user_invalid_payload(client: AsyncClient):
    response = await client.post(
        '/api/users',
        json={
            'username': 'newUser',
            'password': 'newUserPass123',
        }
    )

    assert response.status_code == 422
    error_locations = {tuple(error['loc']) for error in response.json()['detail']}
    assert ("body", "email") in error_locations
    assert ("body", "birth_date") in error_locations

    response = await client.post(
        '/api/users',
        json={
            'username': 'l3',
            'password': 'lt8chr',
            'email': 'invalidEmail.com',
            'birth_date': '2000-01-01'
            }
    )

    assert response.status_code == 422
    errors = response.json()['detail']
    assert isinstance(errors, list)
    assert any(error['loc'][0] == 'body' for error in errors)

    response = await client.post(
        '/api/users',
        json={
            'username': 'invalidUsernameMustBeMoreThan25Character',
            'password': 'test1234',
            'email': 'testuser@example.com',
            'birth_date': '2000-01'
            }
    )

    assert response.status_code == 422
    errors = response.json()['detail']
    assert isinstance(errors, list)
    assert any(error['loc'][0] == 'body' for error in errors)


@pytest.mark.anyio
async def test_login_for_access_token_success(client: AsyncClient):
    await create_test_user(client, username='newUser', email='newUser@example.com', password='newUserPass123')

    response = await client.post(
        '/api/users/token',
        data={
            'username': 'NEWUSER@example.com',
            'password': 'newUserPass123'

        }
    )

    assert response.status_code == 200
    data = response.json()
    assert 'access_token' in data
    assert data['token_type'] == 'Bearer'

    response = await client.delete(
        '/api/users/me',
        headers= {'Authorization': f'Bearer {data['access_token']}'}
    )

    assert response.status_code == 204

    response = await client.post(
        '/api/users/token',
        data={
            'username': 'NEWUSER@example.com',
            'password': 'newUserPass123'

        }
    )

    assert response.status_code == 401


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
async def test_login_validation_error(client: AsyncClient):
    await create_test_user(client, username='newUser', email='newUser@example.com', password='newUserPass123')

    response = await client.post(
            '/api/users/token',
            data={
                'username': 'newUser@example.com'
            }
        )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ["body", "password"]
    assert error['msg'] == 'Field required'

    response = await client.post(
            '/api/users/token',
            data={
                'password': 'newUserPass123'
            }
        )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ["body", "username"]
    assert error['msg'] == 'Field required'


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


@pytest.mark.anyio
async def test_get_current_user_unauthenticated_error(client: AsyncClient):
    response = await client.get(
            '/api/users/me'
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Authentication required"

    response = await client.get(
                '/api/users/me',
                headers={'Authorization': 'Bearer Invalid-Token'}
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token"

    await create_test_user(client, 'temporaryUser', 'temporaryUser@example.com', 'test1234')
    token = await login_test_user(client, 'temporaryUser@example.com', 'test1234')

    delete_response = await client.delete(
        '/api/users/me',
        headers= auth_header(token)
    )
    assert delete_response.status_code == 204

    response = await client.get(
                '/api/users/me',
                headers= auth_header(token)
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'User not found'


@pytest.mark.anyio
async def test_user_update_partial_success(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        '/api/users/me',
        headers= auth_header(token),
        json= {}
    )

    assert response.status_code == 200
    data = response.json()
    assert data['id'] == user['id']
    assert data['username'] == user['username']
    assert data['email'] == user['email']
    assert data['birth_date'] == user['birth_date']

    response = await client.patch(
        '/api/users/me',
        headers= auth_header(token),
        json= {
            'username': 'editedUser',
            'email': 'EditedUser@example.com',
            "birth_date": "1995-05-10"
        }
    )

    assert response.status_code == 200
    data = response.json()
    assert data['username'] == 'editedUser'
    assert data['email'] == 'editeduser@example.com'
    assert data['birth_date'] == "1995-05-10"

    response = await client.patch(
        '/api/users/me',
        headers= auth_header(token),
        json= {
            'username': 'EditedUser',
        }
    )

    assert response.status_code == 200
    assert response.json()['username'] == 'EditedUser'


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("username", "ab"),
        ("username", "x" * 26),
        ("email", "not-an-email"),
        ("birth_date", "2000-99-99"),
    ],
)
@pytest.mark.anyio
async def test_partial_update_invalid_field(
    client: AsyncClient,
    field: str,
    value,
):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        "/api/users/me",
        headers=auth_header(token),
        json={field: value},
    )

    assert response.status_code == 422
    assert any(
        error["loc"][-1] == field
        for error in response.json()["detail"]
    )

    response = await client.patch(
        "/api/users/me",
        headers={
            **auth_header(token),
            "Content-Type": "application/json",
        },
        content='{"username":'
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_user_update_partial_duplicate_email_username(client: AsyncClient):
    await create_test_user(client, 'existUser', 'existUser@example.com', 'test1234')
    await create_test_user(client, 'OrginalUser', 'OrginalUser@example.com', 'test1234')
    token = await login_test_user(client, 'OrginalUser@example.com', 'test1234')
    headers = auth_header(token)

    response = await client.patch(
        '/api/users/me',
        headers= headers,
        json={
            'username': 'EXISTUSER'
        }
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Username already exist'

    response = await client.patch(
        '/api/users/me',
        headers= headers,
        json={
            'email': 'ExIsTuSeR@eXaMpLe.CoM'
        }
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Email already exist'


@pytest.mark.anyio
async def test_user_update_partial_same_username_allowed(client: AsyncClient):
    await create_test_user(
        client,
        username='TestUser',
        email='testuser@example.com',
        password='testpass123',
    )
    token = await login_test_user(
        client,
        email='testuser@example.com',
        password='testpass123',
    )

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={'username': 'tEsTuSeR'},
    )

    assert response.status_code == 200
    assert response.json()['username'] == 'tEsTuSeR'


@pytest.mark.anyio
async def test_user_update_partial_same_email_allowed(client: AsyncClient):
    await create_test_user(
        client,
        username='TestUser',
        email='testuser@example.com',
        password='testpass123',
    )
    token = await login_test_user(
        client,
        email='testuser@example.com',
        password='testpass123',
    )

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={'email': 'TeStUsEr@ExAmPlE.CoM'},
    )

    assert response.status_code == 200
    assert response.json()['email'] == 'testuser@example.com'


@pytest.mark.anyio
async def test_user_update_partial_auth_error(client: AsyncClient):
    await create_test_user(client)

    response = await client.patch(
            '/api/users/me',
            json={
                'username': 'dummyUser'
            }
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Authentication required"

    response = await client.patch(
                '/api/users/me',
                headers={'Authorization': 'Bearer Invalid-Token'},
                json={
                'username': 'dummyUser'
                }
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token"



@pytest.mark.anyio
async def test_delete_user_success(client: AsyncClient):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.delete(
        '/api/users/me',
        headers= auth_header(token)
    )

    assert response.status_code == 204

    response = await client.get(
                '/api/users/me',
                headers= auth_header(token)
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'User not found'


@pytest.mark.anyio
async def test_delete_user_auth_error(client: AsyncClient):
    response = await client.delete(
        '/api/users/me'
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Authentication required'

    response = await client.delete(
        '/api/users/me',
        headers={'Authorization': 'Bearer Invalid-Token'}
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token"


@pytest.mark.anyio
async def test_get_user_success(client: AsyncClient):
    user = await create_test_user(client)

    response = await client.get(
        f'/api/users/{user['id']}'
    )

    assert response.status_code == 200
    data = response.json()
    assert data['id'] == user['id']
    assert data['username'] == user['username']
    assert 'email' not in data
    assert 'password' not in data
    assert 'hashed_password' not in data


@pytest.mark.anyio
async def test_get_user_failed(client: AsyncClient):
    response = await client.get("/api/users/999999")
    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"
