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
    