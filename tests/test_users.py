import asyncio
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

import email_utils
import models
from auth import hash_password, hash_reset_token, verify_password
from config import settings
from database import get_db
from main import app
from tests.conftest import (
    auth_header,
    create_test_todo,
    create_test_user,
    login_test_user,
)


def encode_test_token(payload: dict, key: str | None = None, algorithm: str | None = None) -> str:
    return jwt.encode(
        payload,
        key or settings.secret_key.get_secret_value(),
        algorithm=algorithm or settings.algorithm,
    )


def valid_test_claims(subject: str = '999999') -> dict:
    now = datetime.now(UTC)
    return {
        'sub': subject,
        'iat': now,
        'exp': now + timedelta(minutes=5),
        'token_version': 1,
    }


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
    existing = await create_test_user(
        client=client,
        username='testUser1',
        email='testUser1@example.com',
    )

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
    assert 'email' in response.json()['detail'].lower()

    public_response = await client.get(f"/api/users/{existing['id']}")
    assert public_response.status_code == 200
    assert public_response.json()['username'] == 'testUser1'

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
    assert 'username' in response.json()['detail'].lower()

    public_response = await client.get(f"/api/users/{existing['id']}")
    assert public_response.status_code == 200
    assert public_response.json()['username'] == 'testUser1'


@pytest.mark.anyio
async def test_create_user_integrity_error_is_returned_as_409(
    client: AsyncClient,
    db_session,
    monkeypatch,
):
    async def fail_commit():
        raise IntegrityError(
            'INSERT',
            {},
            Exception(
                'duplicate key value violates unique constraint '
                '"users_email_key"'
            ),
        )

    monkeypatch.setattr(db_session, 'commit', fail_commit)

    response = await client.post(
        '/api/users',
        json={
            'username': 'RaceUser',
            'password': 'testpass123',
            'email': 'race@example.com',
            'birth_date': '2000-01-01',
        },
    )

    assert response.status_code == 409
    assert 'email' in response.json()['detail'].lower()


@pytest.mark.anyio
async def test_create_user_field_boundaries(client: AsyncClient):
    boundary_email = f"{'a' * 64}@{'b' * 51}.com"
    assert len(boundary_email) == 120

    response = await client.post(
        '/api/users',
        json={
            'username': 'abc',
            'password': '12345678',
            'email': boundary_email,
            'birth_date': '2000-01-01',
        },
    )
    assert response.status_code == 201

    response = await client.post(
        '/api/users',
        json={
            'username': 'x' * 25,
            'password': 'p' * 64,
            'email': 'max-user@example.com',
            'birth_date': '2000-01-01',
        },
    )
    assert response.status_code == 201

    response = await client.post(
        '/api/users',
        json={
            'username': 'too-long-password',
            'password': 'p' * 65,
            'email': 'too-long-password@example.com',
            'birth_date': '2000-01-01',
        },
    )
    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'password']
    assert error['type'] == 'string_too_long'
    assert error['ctx']['max_length'] == 64

    response = await client.post(
        '/api/users',
        json={
            'username': 'over-email',
            'password': '12345678',
            'email': f"{'a' * 64}@{'b' * 52}.com",
            'birth_date': '2000-01-01',
        },
    )
    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'email']


@pytest.mark.anyio
async def test_create_user_accepts_exact_age_boundaries(
    client: AsyncClient,
    monkeypatch,
):
    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 30)

    monkeypatch.setattr('schema.date', FrozenDate)

    exact_minimum_birth_date = date(2013, 12, 30)
    exact_maximum_birth_date = date(1906, 12, 30)

    response = await client.post(
        '/api/users',
        json={
            'username': 'MinimumAgeUser',
            'password': 'testpass123',
            'email': 'minimum-age@example.com',
            'birth_date': exact_minimum_birth_date.isoformat(),
        },
    )

    assert response.status_code == 201

    response = await client.post(
        '/api/users',
        json={
            'username': 'MaximumAgeUser',
            'password': 'testpass123',
            'email': 'maximum-age@example.com',
            'birth_date': exact_maximum_birth_date.isoformat(),
        },
    )

    assert response.status_code == 201

    response = await client.post(
        '/api/users',
        json={
            'username': 'TooYoungUser',
            'password': 'testpass123',
            'email': 'too-young@example.com',
            'birth_date': (
                exact_minimum_birth_date + timedelta(days=1)
            ).isoformat(),
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'birth_date']
    assert error['msg'] == 'Value error, User must be at least 13 years old.'

    too_old_birth_date = date(1905, 12, 30)
    response = await client.post(
        '/api/users',
        json={
            'username': 'TooOldUser',
            'password': 'testpass123',
            'email': 'too-old@example.com',
            'birth_date': too_old_birth_date.isoformat(),
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'birth_date']
    assert error['msg'] == 'Value error, Birth date is too old.'


@pytest.mark.anyio
async def test_create_user_leap_day_adjacent_age_boundaries(
    client: AsyncClient,
    monkeypatch,
):
    class FrozenDate(date):
        frozen_today: date

        @classmethod
        def today(cls):
            return cls.frozen_today

    frozen_today = date(2025, 2, 28)
    FrozenDate.frozen_today = frozen_today
    monkeypatch.setattr('schema.date', FrozenDate)

    response = await client.post(
        '/api/users',
        json={
            'username': 'LeapMinimumUser',
            'password': 'testpass123',
            'email': 'leap-minimum@example.com',
            'birth_date': '2012-02-29',
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'birth_date']
    assert error['msg'] == 'Value error, User must be at least 13 years old.'

    frozen_today = date(2025, 3, 1)
    FrozenDate.frozen_today = frozen_today

    response = await client.post(
        '/api/users',
        json={
            'username': 'LeapMinimumUser',
            'password': 'testpass123',
            'email': 'leap-minimum@example.com',
            'birth_date': '2012-02-29',
        },
    )

    assert response.status_code == 201

    frozen_today = date(2024, 2, 28)
    FrozenDate.frozen_today = frozen_today

    response = await client.post(
        '/api/users',
        json={
            'username': 'LeapBeforeMaximumUser',
            'password': 'testpass123',
            'email': 'leap-before-maximum@example.com',
            'birth_date': '1904-02-29',
        },
    )

    assert response.status_code == 201

    frozen_today = date(2024, 3, 1)
    FrozenDate.frozen_today = frozen_today

    response = await client.post(
        '/api/users',
        json={
            'username': 'LeapMaximumUser',
            'password': 'testpass123',
            'email': 'leap-maximum@example.com',
            'birth_date': '1904-02-29',
        },
    )

    assert response.status_code == 201

    frozen_today = date(2025, 3, 1)
    FrozenDate.frozen_today = frozen_today

    response = await client.post(
        '/api/users',
        json={
            'username': 'LeapTooOldUser',
            'password': 'testpass123',
            'email': 'leap-too-old@example.com',
            'birth_date': '1904-02-29',
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'birth_date']
    assert error['msg'] == 'Value error, Birth date is too old.'


@pytest.mark.anyio
async def test_create_user_invalid_fields(client: AsyncClient):
    response = await client.post(
        '/api/users',
        json={}
    )

    assert response.status_code == 422
    errors = {tuple(error['loc']): error for error in response.json()['detail']}

    assert set(errors) == {
        ('body', 'email'),
        ('body', 'birth_date'),
        ('body', 'username'),
        ('body', 'password')
    }
    assert errors[('body', 'email')]['type'] == 'missing'
    assert errors[('body', 'birth_date')]['type'] == 'missing'
    assert errors[('body', 'username')]['type'] == 'missing'
    assert errors[('body', 'password')]['type'] == 'missing'

    response = await client.post(
        '/api/users',
        json={
            'username': 'l3',
            'password': 'lt8chr',
            'email': 'invalidEmail.com',
            'birth_date': (date.today() + timedelta(days=1)).isoformat()
            }
    )

    assert response.status_code == 422
    errors = {
        tuple(error['loc']): error
        for error in response.json()['detail']
    }

    assert set(errors) == {
        ('body', 'username'),
        ('body', 'password'),
        ('body', 'email'),
        ('body', 'birth_date')
    }
    assert errors[('body', 'username')]['type'] == 'string_too_short'
    assert errors[('body', 'username')]['ctx']['min_length'] == 3
    assert errors[('body', 'password')]['type'] == 'string_too_short'
    assert errors[('body', 'password')]['ctx']['min_length'] == 8
    assert errors[('body', 'email')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['msg'] == (
        'Value error, Birth date cannot be in the future.'
    )

    response = await client.post(
        '/api/users',
        json={
            'username': 'invalidUsernameMustBeMoreThan25Character',
            'password': 'x' * 65,
            'email': f'{'x' * 100}@{'y' * 16}.com',
            'birth_date': (
                date.today().replace(
                    year=date.today().year - settings.maximum_age - 1
                )
            ).isoformat()
            }
    )

    assert response.status_code == 422
    errors = {
        tuple(error['loc']): error
        for error in response.json()['detail']
    }

    assert set(errors) == {
        ('body', 'username'),
        ('body', 'birth_date'),
        ('body', 'password'),
        ('body', 'email')
    }
    assert errors[('body', 'username')]['type'] == 'string_too_long'
    assert errors[('body', 'username')]['ctx']['max_length'] == 25
    assert errors[('body', 'password')]['type'] == 'string_too_long'
    assert errors[('body', 'password')]['ctx']['max_length'] == 64
    assert errors[('body', 'birth_date')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['msg'] == (
        'Value error, Birth date is too old.'
    )


@pytest.mark.anyio
async def test_create_user_unknown_fields(client: AsyncClient):
    response = await client.post(
        '/api/users',
        json={
            'username': 'UnknownFieldUser',
            'password': 'testpass123',
            'email': 'unknown-field@example.com',
            'birth_date': '2000-01-01',
            'unexpected': 'ignored',
        },
    )

    assert response.status_code == 201


@pytest.mark.parametrize(
    'invalid_input',
    [
        ' test',
        'test ',
        'test value',
        '        ',
        'test\tvalue',
        'test\nvalue',
        'test\x00value',
    ],
)
@pytest.mark.anyio
async def test_create_user_rejects_invalid_username_password_whitespace(
    client: AsyncClient,
    invalid_input: str,
):
    response = await client.post(
        '/api/users',
        json={
            'username': invalid_input,
            'password': invalid_input,
            'email': 'invalid-username@example.com',
            'birth_date': '2000-01-01',
        },
    )

    assert response.status_code == 422
    errors_by_field = {
        tuple(error['loc']): error
        for error in response.json()['detail']
    }

    assert set(errors_by_field) == {
        ('body', 'username'),
        ('body', 'password'),
    }


@pytest.mark.parametrize(
    ('first_user', 'second_user'),
    [
        (
            {
                'username': 'ConcurrentEmailUser',
                'email': 'concurrent-email@example.com',
                'password': 'firstPassword123',
                'birth_date': '2000-01-01',
            },
            {
                'username': 'DifferentEmailUser',
                'email': 'CONCURRENT-EMAIL@EXAMPLE.COM',
                'password': 'secondPassword123',
                'birth_date': '2000-01-01',
            },
        ),
        (
            {
                'username': 'ConcurrentNameUser',
                'email': 'concurrent-name-one@example.com',
                'password': 'firstPassword123',
                'birth_date': '2000-01-01',
            },
            {
                'username': 'CONCURRENTNAMEUSER',
                'email': 'concurrent-name-two@example.com',
                'password': 'secondPassword123',
                'birth_date': '2000-01-01',
            },
        ),
    ],
)
@pytest.mark.anyio
async def test_create_user_concurrent_requests(
    client: AsyncClient,
    test_engine,
    first_user: dict,
    second_user: dict,
):
    session_factory = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        responses = await asyncio.gather(
            client.post('/api/users', json=first_user),
            client.post('/api/users', json=second_user),
        )

        status_codes = sorted(response.status_code for response in responses)
        assert status_codes in ([201, 400], [201, 409])

        loser = next(response for response in responses if response.status_code != 201)
        assert loser.json() in (
            {'detail': 'Email already exist.'},
            {'detail': 'Username already exist.'},
            {'detail': 'Email or username already exist.'},
        )
        winner = next(response for response in responses if response.status_code == 201)
        winner_username = winner.json()['username']

        async with session_factory() as verification_session:
            result = await verification_session.execute(
                select(models.User)
                .where(
                    or_(
                        func.lower(models.User.username).in_([
                            first_user['username'].lower(),
                            second_user['username'].lower(),
                        ]),
                        func.lower(models.User.email).in_([
                            first_user['email'].lower(),
                            second_user['email'].lower(),
                        ]),
                    )
                )
            )
            verification_users = result.scalars().all()
            assert len(verification_users) == 1
            assert verification_users[0].username == winner_username

            winning_password = (
                first_user['password']
                if winner_username == first_user['username']
                else second_user['password']
            )
            assert verify_password(
                winning_password,
                verification_users[0].hashed_password,
            )

    finally:
        async with session_factory() as cleanup_session:
            result = await cleanup_session.execute(
                select(models.User)
                .where(
                    or_(
                        func.lower(models.User.username).in_([
                            first_user['username'].lower(),
                            second_user['username'].lower(),
                        ]),
                        func.lower(models.User.email).in_([
                            first_user['email'].lower(),
                            second_user['email'].lower(),
                        ]),
                    )
                )
            )
            cleanup_users = result.scalars().all()
            for cleanup_user in cleanup_users:
                await cleanup_session.delete(cleanup_user)
            if cleanup_users:
                await cleanup_session.commit()


@pytest.mark.anyio
async def test_login_success(client: AsyncClient):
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
async def test_login_username_password_error(client: AsyncClient):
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
async def test_login_invalid_fields(client: AsyncClient):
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
@pytest.mark.parametrize(
    ('username', 'password'),
    [
        ('', 'validPass123'),
        ('login-edge@example.com', ''),
        ('', ''),
    ],
)
async def test_login_rejects_empty_form_values(
    client: AsyncClient,
    username: str,
    password: str,
):
    await create_test_user(
        client,
        username='loginEdgeUser',
        email='login-edge@example.com',
        password='validPass123',
    )

    response = await client.post(
        '/api/users/token',
        data={
            'username': username,
            'password': password,
        },
    )

    assert response.status_code == 422
    locations = {
        tuple(error['loc'])
        for error in response.json()['detail']
    }
    if not username:
        assert ('body', 'username') in locations
    if not password:
        assert ('body', 'password') in locations


@pytest.mark.anyio
@pytest.mark.parametrize(
    'password',
    [
        'password with whitespace',
        'password\u00a0whitespace',
        'password\nwith control',
        'password\x00with control',
    ],
)
async def test_login_rejects_invalid_password_forms(
    client: AsyncClient,
    password: str,
):
    await create_test_user(
        client,
        username='loginEdgeUser',
        email='login-edge@example.com',
        password='validPass123',
    )

    response = await client.post(
        '/api/users/token',
        data={
            'username': 'login-edge@example.com',
            'password': password,
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'password']


@pytest.mark.anyio
async def test_login_overlong_password_remains_credential_error(
    client: AsyncClient,
):
    await create_test_user(
        client,
        username='loginEdgeUser',
        email='login-edge@example.com',
        password='validPass123',
    )

    response = await client.post(
        '/api/users/token',
        data={
            'username': 'login-edge@example.com',
            'password': 'x' * 65,
        },
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Incorrect email or password!'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('content_type', 'content'),
    [
        ('application/json', '{"username":"login-edge@example.com","password":"validPass123"}'),
        ('text/plain', 'username=login-edge@example.com&password=validPass123'),
    ],
)
async def test_login_requires_urlencoded_or_multipart_form(
    client: AsyncClient,
    content_type: str,
    content: str,
):
    response = await client.post(
        '/api/users/token',
        headers={'Content-Type': content_type},
        content=content,
    )

    assert response.status_code == 422
    errors = response.json()['detail']
    locations = {tuple(error['loc']) for error in errors}
    assert ('body', 'username') in locations
    assert ('body', 'password') in locations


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
    assert response.json()['detail'] == "Authentication required."

    response = await client.get(
                '/api/users/me',
                headers={'Authorization': 'Bearer Invalid-Token'}
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token."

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
    assert response.json()['detail'] == 'User not found.'


@pytest.mark.anyio
@pytest.mark.parametrize('claim', ['sub', 'exp', 'iat', 'token_version'])
async def test_get_current_user_rejects_missing_required_claim(client: AsyncClient, claim: str):
    payload = valid_test_claims()
    del payload[claim]

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f"Bearer {encode_test_token(payload)}"},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'


@pytest.mark.anyio
async def test_get_current_user_rejects_expired_wrong_key_and_algorithm(client: AsyncClient):
    expired_claims = valid_test_claims()
    expired_claims['exp'] = datetime.now(UTC) - timedelta(seconds=1)

    tokens = [
        encode_test_token(expired_claims),
        encode_test_token(valid_test_claims(), key='w' * 64),
        encode_test_token(valid_test_claims(), key='h' * 64, algorithm='HS512'),
    ]

    for token in tokens:
        response = await client.get(
            '/api/users/me',
            headers={'Authorization': f'Bearer {token}'},
        )

        assert response.status_code == 401
        assert response.json()['detail'] == 'Invalid or expire token.'


@pytest.mark.anyio
@pytest.mark.parametrize(
    'subject',
    [
        'not-an-integer',
        ' 1',
        '+1',
        '-1',
        '01',
        '1\n',
        1.5,
        True,
        '9' * 5000,
    ],
)
async def test_get_current_user_rejects_invalid_subject_types(
    client: AsyncClient,
    db_session,
    subject,
):
    db_session.add(models.User(
        id=1,
        username='SubjectTestUser',
        email='subject-test@example.com',
        hashed_password='unused',
        birth_date=date(2000, 1, 1),
    ))
    await db_session.flush()

    payload = valid_test_claims()
    payload['sub'] = subject

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f"Bearer {encode_test_token(payload)}"},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'

    

@pytest.mark.anyio
@pytest.mark.parametrize(
    'authorization',
    [
        'Basic not-a-bearer-token',
        'Bearer',
        'Bearer ',
        'Bearer not-a-jwt',
    ],
)
async def test_get_current_user_rejects_malformed_authorization(
    client: AsyncClient,
    authorization: str,
):
    response = await client.get(
        '/api/users/me',
        headers={'Authorization': authorization},
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    'token_version',
    [
        0,
        -1,
        1.5,
        '1',
        True
    ]
)
@pytest.mark.anyio
async def test_get_current_user_token_version_non_integer_rejected(client: AsyncClient, token_version):
    await create_test_user(client)
    
    payload = {
        'sub': '1',
        'token_version': token_version,
        'iat': datetime.now(UTC),
        'exp': datetime.now(UTC) + timedelta(minutes=5),
    }
    invalid_token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f'Bearer {invalid_token}'},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'

@pytest.mark.anyio
async def test_send_email(monkeypatch):
    smtp_send = AsyncMock()
    monkeypatch.setattr(email_utils.aiosmtplib, 'send', smtp_send)

    await email_utils.send_email(
        to_email='person@example.com',
        subject='Test subject',
        plain_text='Test body',
        html_content='<p>Test body</p>',
    )

    smtp_send.assert_awaited_once()
    message = smtp_send.await_args.args[0]
    kwargs = smtp_send.await_args.kwargs

    assert str(message['to']) == 'person@example.com'
    assert str(message['subject']) == 'Test subject'
    assert message['from'] is not None
    assert kwargs['hostname'] == email_utils.settings.mail_server
    assert kwargs['port'] == email_utils.settings.mail_port


@pytest.mark.anyio
async def test_forgot_password_sends_email(client: AsyncClient, db_session):
    response_message = {
        "message": "If an account exists with this email, you will receive password reset instructions."
    }

    user = await create_test_user(client)

    with patch(
        "routers.users.send_password_reset_email",
        new_callable=AsyncMock,
    ) as mock_send:
        unknown_response = await client.post(
            '/api/users/forgot-password',
            json={'email': 'notExistingEmail@example.com'},
        )

        assert unknown_response.status_code == 202
        assert unknown_response.json() == response_message
        mock_send.assert_not_awaited()

        response = await client.post(
            "/api/users/forgot-password",
            json={"email": user['email'].swapcase()},
        )

        assert response.status_code == 202
        assert response.json() == response_message
        assert response.json() == unknown_response.json()
        mock_send.assert_awaited_once()
        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["to_email"] == user['email']
        assert call_kwargs["username"] == user['username']
        assert "token" in call_kwargs

    plaintext_token = call_kwargs['token']

    result = await db_session.execute(
        select(models.PasswordResetToken)
        .where(models.PasswordResetToken.user_id == user['id'])
    )
    reset_token = result.scalars().first()

    assert reset_token is not None
    assert reset_token.token_hash == hash_reset_token(plaintext_token)
    assert reset_token.token_hash != plaintext_token
    assert len(reset_token.token_hash) == 64


@pytest.mark.anyio
async def test_forgot_password_integrity_error(
    client: AsyncClient,
    db_session,
    monkeypatch,
):
    user = await create_test_user(client)

    async def fail_commit():
        raise IntegrityError(
            'INSERT',
            {},
            Exception(
                'duplicate key value violates unique constraint '
                '"password_reset_tokens_token_hash_key"'
            ),
        )

    monkeypatch.setattr(db_session, 'commit', fail_commit)

    response = await client.post(
        '/api/users/forgot-password',
        json={'email': user['email']},
    )

    assert response.status_code == 500
    assert response.json()['detail'] == 'Could not create password reset request.'


@pytest.mark.anyio
async def test_fogot_password_invalid_fields(client: AsyncClient):
    response = await client.post(
        '/api/users/forgot-password',
        json={}
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'email']
    assert error['type'] == 'missing'

    response = await client.post(
        '/api/users/forgot-password',
        json={
            'email': 'malformed-email-address'
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'email']
    assert error['ctx']['reason'] == 'An email address must have an @-sign.'

    response = await client.post(
        '/api/users/forgot-password',
        json={
            'email': f'{'x' * 100}@{'y'*16}.com'
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'email']
    assert error['type'] == 'too_long'
    assert error['ctx']['max_length'] == 120


@pytest.mark.anyio
async def test_forgot_password_concurrent_requests(
    client: AsyncClient, 
    test_engine
):
    session_factory = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False
    )

    async with session_factory() as setup_session:
        new_user = models.User(
            username='concurrentTestUser',
            email='concurrent@example.com',
            hashed_password=hash_password('testPassword123'),
            birth_date=date(2000,1,1)
        )

        setup_session.add(new_user)
        await setup_session.flush()
        await setup_session.commit()
        user_id = new_user.id

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with patch(
            'routers.users.send_password_reset_email',
            new_callable= AsyncMock
        ) as mock_send:
            responses = await asyncio.gather(
                client.post(
                    '/api/users/forgot-password',
                    json={
                        'email': new_user.email
                    }
                ),
                client.post(
                    '/api/users/forgot-password',
                    json={
                        'email': new_user.email
                    }
                )
            )

            assert sorted(response.status_code for response in responses) == [202, 202]
            assert mock_send.await_count == 2

            sent_tokens = [
                call.kwargs['token']
                for call in mock_send.await_args_list
            ]

        async with session_factory() as verification_session:
            result = await verification_session.execute(
                select(models.PasswordResetToken).where(
                    models.PasswordResetToken.user_id == user_id
                )
            )
            stored_tokens = result.scalars().all()

        assert len(stored_tokens) == 1
        assert stored_tokens[0].token_hash in {
            hash_reset_token(token)
            for token in sent_tokens
        }
    finally:
        async with session_factory() as cleanup_session:
            result = await cleanup_session.execute(
                select(models.User).where(models.User.id == user_id)
            )
            cleanup_user = result.scalars().first()
            if cleanup_user is not None:
                await cleanup_session.delete(cleanup_user)
                await cleanup_session.commit()


@pytest.mark.anyio
async def test_reset_password_success(client: AsyncClient, db_session):
    user = await create_test_user(client, password='oldPassword123')
    access_token_before = await login_test_user(client, password='oldPassword123')

    with patch(
        'routers.users.send_password_reset_email',
        new_callable= AsyncMock
    ) as mock_send:
        forgot_response = await client.post(
            '/api/users/forgot-password',
            json={'email': user['email']}
        )
        mock_send.assert_awaited_once()

    assert forgot_response.status_code == 202
    reset_token = mock_send.await_args.kwargs['token']
    assert isinstance(reset_token, str)
    assert reset_token

    response = await client.post(
        "/api/users/reset-password",
        json={"token": reset_token, "new_password": "oldPassword123"},
    )

    assert response.status_code == 400
    assert response.json()['detail'] == "Choose a different password from previous one."

    response = await client.post(
        "/api/users/reset-password",
        json={"token": reset_token, "new_password": "newPassword123"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": "Password reset successfully. You can now log in with your new password."
    }

    response = await client.post(
        "/api/users/reset-password",
        json={"token": reset_token, "new_password": "testPassword123"},
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Invalid or expired reset token.'

    result = await db_session.execute(
        select(models.User).where(models.User.id == user["id"])
    )
    reset_user = result.scalars().first()
    assert reset_user is not None
    assert verify_password("newPassword123", reset_user.hashed_password)
    assert not verify_password('oldPassword123', reset_user.hashed_password)

    result = await db_session.execute(
        select(models.PasswordResetToken).where(models.PasswordResetToken.user_id == user['id'])
    )
    reset_token = result.scalars().first()
    assert reset_token is None

    result = await db_session.execute(
        select(models.User).where(models.User.id == user['id'])
    )
    db_user = result.scalars().first()

    assert db_user.token_version == 2

    response = await client.get(
        '/api/users/me',
        headers= auth_header(access_token_before)
    )
    assert response.status_code == 401

    access_token_after = await login_test_user(client, password='newPassword123')
    assert access_token_before != access_token_after

    old_login_response = await client.post(
        "/api/users/token",
        data={"username": user["email"], "password": "oldPassword123"},
    )
    new_login_response = await client.post(
        "/api/users/token",
        data={"username": user["email"], "password": "newPassword123"},
    )
    assert old_login_response.status_code == 401
    assert new_login_response.status_code == 200


@pytest.mark.anyio
async def test_reset_password_invalid_token(client: AsyncClient):
    response = await client.post(
        "/api/users/reset-password",
        json={"token": "invalid-token", "new_password": "newpassword123"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid or expired reset token."


@pytest.mark.anyio
async def test_reset_password_expired_token(client: AsyncClient, db_session):
    user = await create_test_user(client)
    token = "expired-reset-token"

    db_session.add(
        models.PasswordResetToken(
            user_id=user["id"],
            token_hash=hash_reset_token(token),
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    await db_session.commit()

    response = await client.post(
        "/api/users/reset-password",
        json={"token": token, "new_password": "newpassword123"},
    ) 

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid or expired reset token."

    reset_result = await db_session.execute(select(models.PasswordResetToken).where(models.PasswordResetToken.user_id == user['id']))
    db_reset_token = reset_result.scalars().first()

    assert db_reset_token is None

    user_result = await db_session.execute(
        select(models.User).where(models.User.id == user['id'])
    )
    unchanged_user = user_result.scalars().first()
    assert unchanged_user is not None
    assert verify_password('testpass123', unchanged_user.hashed_password)
    assert not verify_password('newpassword123', unchanged_user.hashed_password)
    assert unchanged_user.token_version == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('expiry_offset', 'expected_status'),
    [
        (timedelta(seconds=1), 200),
        (timedelta(0), 400),
        (timedelta(seconds=-1), 400),
    ],
)
async def test_reset_password_expiry_boundaries(
    client: AsyncClient,
    db_session,
    monkeypatch,
    expiry_offset: timedelta,
    expected_status: int,
):
    user = await create_test_user(client)
    token = f'expiry-boundary-{expiry_offset.total_seconds()}'
    frozen_now = datetime.now(UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return frozen_now.replace(tzinfo=None)
            return frozen_now

    monkeypatch.setattr('routers.users.datetime', FrozenDateTime)

    db_session.add(
        models.PasswordResetToken(
            user_id=user['id'],
            token_hash=hash_reset_token(token),
            expires_at=frozen_now + expiry_offset,
        )
    )
    await db_session.commit()

    response = await client.post(
        '/api/users/reset-password',
        json={'token': token, 'new_password': 'boundarypass123'},
    )

    assert response.status_code == expected_status

    user_result = await db_session.execute(
        select(models.User).where(models.User.id == user['id'])
    )
    updated_user = user_result.scalars().first()
    assert updated_user is not None

    reset_result = await db_session.execute(
        select(models.PasswordResetToken).where(
            models.PasswordResetToken.user_id == user['id']
        )
    )

    if expected_status == 200:
        assert verify_password('boundarypass123', updated_user.hashed_password)
        assert updated_user.token_version == 2
        assert reset_result.scalars().first() is None
    else:
        assert verify_password('testpass123', updated_user.hashed_password)
        assert updated_user.token_version == 1
        assert reset_result.scalars().first() is None


@pytest.mark.anyio
async def test_reset_password_multiple_request(client: AsyncClient, db_session):
    user = await create_test_user(client)

    with patch(
        'routers.users.send_password_reset_email',
        new_callable=AsyncMock
    ) as mock_send:
        first_response = await client.post(
            '/api/users/forgot-password',
            json={'email': user['email']}
        )
        second_response = await client.post(
            '/api/users/forgot-password',
            json={'email': user['email']}
        )

    assert first_response.status_code == 202
    assert second_response.status_code == 202
    assert mock_send.await_count == 2

    first_token = mock_send.await_args_list[0].kwargs["token"]
    second_token = mock_send.await_args_list[1].kwargs["token"]

    result = await db_session.execute(
        select(models.PasswordResetToken).where(
            models.PasswordResetToken.user_id == user["id"]
        )
    )
    tokens = result.scalars().all()

    assert len(tokens) == 1
    assert tokens[0].token_hash == hash_reset_token(second_token)
    assert tokens[0].token_hash != hash_reset_token(first_token)

    old_reset = await client.post(
        "/api/users/reset-password",
        json={"token": first_token, "new_password": "replacement123"},
    )
    assert old_reset.status_code == 400

    new_reset = await client.post(
        "/api/users/reset-password",
        json={"token": second_token, "new_password": "replacement123"},
    )
    assert new_reset.status_code == 200


@pytest.mark.anyio
async def test_reset_password_deleted_user(client: AsyncClient, db_session):
    user = await create_test_user(client)
    token = await login_test_user(client)

    with patch(
        'routers.users.send_password_reset_email',
        new_callable= AsyncMock
    ) as mock_send:
        response = await client.post(
            '/api/users/forgot-password',
            json= {'email': user['email']}
        )

    assert response.status_code == 202

    mock_send.assert_awaited_once()
    reset_token = mock_send.await_args.kwargs["token"]

    delete_response = await client.delete(
        '/api/users/me',
        headers= auth_header(token)
    )
    assert delete_response.status_code == 204

    old_reset = await client.post(
        "/api/users/reset-password",
        json={"token": reset_token, "new_password": "replacement123"},
    )
    assert old_reset.status_code == 400


@pytest.mark.parametrize(
        'password',
        [
            '        ',
            '  pass  ',
            'new  pass',
            'new\npass',
            'new\tpass',
            'new\x00pass'
        ]
)
@pytest.mark.anyio
async def test_reset_password_whitespace_control_characters(client: AsyncClient, password: str):
    response = await client.post(
        '/api/users/reset-password',
        json={
            'token': 'test token',
            'new_password': password
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']


@pytest.mark.anyio
async def test_reset_password_invalid_fields(client: AsyncClient):
    response = await client.post(
        '/api/users/reset-password',
        json={
            'token': 'test token',
            'new_password': 'lt3chr'
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']
    assert error['ctx'] == {'min_length': 8}

    response = await client.post(
        '/api/users/reset-password',
        json={
            'token': 'test token',
            'new_password': 'x' * 65
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']
    assert error['ctx'] == {'max_length': 64}


@pytest.mark.anyio
async def test_reset_password_missing_fields(client: AsyncClient):
    response = await client.post(
        '/api/users/reset-password',
        json={}
    )

    assert response.status_code == 422
    errors = {tuple(error['loc']): error for error in response.json()['detail']}
    assert set(errors) == {
        ('body', 'new_password'),
        ('body', 'token')
    }
    assert errors[('body', 'new_password')]['type'] == 'missing'
    assert errors[('body', 'new_password')]['msg'] == 'Field required'
    assert errors[('body', 'token')]['type'] == 'missing'
    assert errors[('body', 'token')]['msg'] == 'Field required'


@pytest.mark.anyio
async def test_reset_password_malformed_json(client: AsyncClient):
    response = await client.post(
        '/api/users/reset-password',
        headers={
            "Content-Type": "application/json",
        },
        content='{"password":'
    )

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["type"] == "json_invalid"
    assert error["loc"] == ["body", 12]
    assert error["msg"] == "JSON decode error"
    assert error["ctx"] == {"error": "Expecting value"}


@pytest.mark.anyio
async def test_reset_password_integrity_error(client: AsyncClient, monkeypatch, db_session):
    user = await create_test_user(client)

    with patch(
        'routers.users.send_password_reset_email',
        new_callable= AsyncMock
    ) as send_mock:
        forgot_response = await client.post(
            '/api/users/forgot-password',
            json={'email': user['email']}
        )

        assert forgot_response.status_code == 202
        reset_token = send_mock.call_args.kwargs['token']

    async def fail_commit():
        raise IntegrityError(
            'INSERT',
            {},
            Exception(
                'duplicate key value violates unique constraint '
                '"reset password token"'
            ),
        )

    monkeypatch.setattr(db_session, 'commit', fail_commit)
    rollback = AsyncMock(wraps=db_session.rollback)
    monkeypatch.setattr(db_session, 'rollback', rollback)

    response = await client.post(
        '/api/users/reset-password',
        json={
            'token': reset_token,
            'new_password': 'newPass123'
        },
    )

    assert response.status_code == 500
    assert response.json()['detail'] == 'Could not reset password.'
    rollback.assert_awaited_once()

    result = await db_session.execute(
        select(models.User).where(models.User.id == user['id'])
    )
    unchanged_user = result.scalars().first()
    assert unchanged_user is not None
    assert verify_password('testpass123', unchanged_user.hashed_password)
    assert unchanged_user.token_version == 1

    result = await db_session.execute(
        select(models.PasswordResetToken).where(
            models.PasswordResetToken.token_hash == hash_reset_token(reset_token)
        )
    )
    assert result.scalars().first() is not None


@pytest.mark.anyio
async def test_reset_password_concurrent_request(
    client: AsyncClient,
    test_engine,
):
    session_factory = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )
    reset_token = 'concurrent-reset-token'
    first_password = 'firstPassword123'
    second_password = 'secondPassword123'

    async with session_factory() as setup_session:
        user = models.User(
            username='ConcurrentResetUser',
            email='concurrent-reset@example.com',
            hashed_password=hash_password('oldPassword123'),
            birth_date=date(2000, 1, 1),
        )
        setup_session.add(user)
        await setup_session.flush()
        setup_session.add(
            models.PasswordResetToken(
                user_id=user.id,
                token_hash=hash_reset_token(reset_token),
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        await setup_session.commit()
        user_id = user.id

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        responses = await asyncio.gather(
            client.post(
                '/api/users/reset-password',
                json={
                    'token': reset_token,
                    'new_password': first_password,
                },
            ),
            client.post(
                '/api/users/reset-password',
                json={
                    'token': reset_token,
                    'new_password': second_password,
                },
            ),
        )

        assert sorted(response.status_code for response in responses) == [200, 400]
        assert [response.json() for response in responses].count(
            {'detail': 'Invalid or expired reset token.'}
        ) == 1

        async with session_factory() as verification_session:
            result = await verification_session.execute(
                select(models.User).where(models.User.id == user_id)
            )
            updated_user = result.scalars().one()
            assert updated_user.token_version == 2

            passwords = [
                verify_password(first_password, updated_user.hashed_password),
                verify_password(second_password, updated_user.hashed_password),
            ]
            assert passwords.count(True) == 1
    finally:
        async with session_factory() as cleanup_session:
            result = await cleanup_session.execute(
                select(models.User).where(models.User.id == user_id)
            )
            cleanup_user = result.scalars().first()
            if cleanup_user is not None:
                await cleanup_session.delete(cleanup_user)
                await cleanup_session.commit()


@pytest.mark.anyio
async def test_change_password_success(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_test_user(client)

    with patch(
        'routers.users.send_password_reset_email',
        new_callable=AsyncMock
    ) as mock_send:
        forgot_response = await client.post(
            '/api/users/forgot-password',
            json={'email': user['email']}
        )
        mock_send.assert_awaited_once()
        reset_token = mock_send.call_args.kwargs['token']

        assert forgot_response.status_code == 202
        assert reset_token is not None

    response = await client.patch(
        "/api/users/me/password",
        headers=auth_header(token),
        json={
            "current_password": "testpass123",
            "new_password": "changedpassword123",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"message": "Password changed successfully"}

    old_token_response = await client.get(
        "/api/users/me",
        headers=auth_header(token),
    )
    assert old_token_response.status_code == 401
    assert old_token_response.json()['detail'] == "Invalid or expire token."

    reset_response = await client.post(
        '/api/users/reset-password',
        json={
            'token': reset_token,
            'new_password': 'newPassword123'
        }
    )

    assert reset_response.status_code == 400
    assert reset_response.json()['detail'] == 'Invalid or expired reset token.'

    old_login = await client.post(
        "/api/users/token",
        data={"username": user["email"], "password": "testpass123"},
    )
    new_login = await client.post(
        "/api/users/token",
        data={"username": user["email"], "password": "changedpassword123"},
    )
    assert old_login.status_code == 401
    assert new_login.status_code == 200
    new_token = new_login.json()['access_token']

    response = await client.patch(
        "/api/users/me/password",
        headers=auth_header(new_token),
        json={
            "current_password": "changedpassword123",
            "new_password": "changedpassword123",
        },
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Choose a different password from previous one.'


@pytest.mark.anyio
async def test_change_password_wrong_current_password(client: AsyncClient):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        "/api/users/me/password",
        headers=auth_header(token),
        json={
            "current_password": "wrongpassword",
            "new_password": "changedpassword123",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Current password is incorrect."


@pytest.mark.parametrize(
        'password',
        [
            '        ',
            '  pass  ',
            'new  pass',
            'new\npass',
            'new\tpass',
            'new\x00pass'
        ]
)
@pytest.mark.anyio
async def test_change_password_whitespace_control_character(client: AsyncClient, password: str):
    await create_test_user(client, password='orginalPass123')
    token = await login_test_user(client, password='orginalPass123')
    headers = auth_header(token)

    response = await client.patch(
        '/api/users/me/password',
        headers= headers,
        json={
            'current_password' : 'orginalPass123',
            'new_password' : password
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']

    response = await client.patch(
        '/api/users/me/password',
        headers=headers,
        json={
            'current_password': password,
            'new_password': 'validNewPass123',
        },
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'current_password']


@pytest.mark.anyio
async def test_change_password_invalid_fields(client: AsyncClient):
    await create_test_user(client, password='oldPass123')
    token = await login_test_user(client, password='oldPass123')
    headers = auth_header(token)

    response = await client.patch(
        '/api/users/me/password',
        headers= headers,
        json={
            'current_password' : 'orginalPass123',
            'new_password' : 'lt8chr'
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']
    assert error['ctx'] == {'min_length': 8}

    response = await client.patch(
        '/api/users/me/password',
        headers= headers,
        json={
            'current_password' : 'orginalPass123',
            'new_password' : 'x' * 65
        }
    )

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'new_password']
    assert error['ctx'] == {'max_length': 64}


@pytest.mark.anyio
async def test_change_password_missing_fields(client: AsyncClient):
    await create_test_user(client, password='oldPass123')
    token = await login_test_user(client, password='oldPass123')
    headers = auth_header(token)

    response = await client.patch(
        '/api/users/me/password',
        headers= headers,
        json={}
    )

    assert response.status_code == 422
    errors = {tuple(error['loc']): error for error in response.json()['detail']}
    assert set(errors) == {
        ('body', 'new_password'),
        ('body', 'current_password')
    }
    assert errors[('body', 'new_password')]['type'] == 'missing'
    assert errors[('body', 'new_password')]['msg'] == 'Field required'
    assert errors[('body', 'current_password')]['type'] == 'missing'
    assert errors[('body', 'current_password')]['msg'] == 'Field required'


@pytest.mark.anyio
async def test_change_password_malformed_json(client: AsyncClient):
    await create_test_user(client, password='oldPass123')
    token = await login_test_user(client, password='oldPass123')

    response = await client.patch(
        '/api/users/me/password',
        headers={
            **auth_header(token),
            "Content-Type": "application/json",
        },
        content='{"password":'
    )

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["type"] == "json_invalid"
    assert error["loc"] == ["body", 12]
    assert error["msg"] == "JSON decode error"
    assert error["ctx"] == {"error": "Expecting value"}


@pytest.mark.anyio
async def test_change_password_integrity_error(client: AsyncClient, monkeypatch, db_session):
    user = await create_test_user(client, password='oldpass123')
    token = await login_test_user(client, password='oldpass123')

    async def fail_commit():
        raise IntegrityError(
            'INSERT',
            {},
            Exception(
                'duplicate key value violates unique constraint '
                '"reset password token"'
            ),
        )

    monkeypatch.setattr(db_session, 'commit', fail_commit)
    rollback = AsyncMock(wraps=db_session.rollback)
    monkeypatch.setattr(db_session, 'rollback', rollback)

    response = await client.patch(
        '/api/users/me/password',
        headers= auth_header(token),
        json={
            'current_password': 'oldpass123',
            'new_password': 'newPass123'
        },
    )

    assert response.status_code == 500
    assert response.json()['detail'] == 'Could not change password.'
    rollback.assert_awaited_once()

    result = await db_session.execute(
        select(models.User).where(models.User.id == user['id'])
    )
    unchanged_user = result.scalars().first()
    assert unchanged_user is not None
    assert verify_password('oldpass123', unchanged_user.hashed_password)
    assert unchanged_user.token_version == 1


@pytest.mark.anyio
async def test_change_password_concurrent_requests(client: AsyncClient, test_engine):
    session_factory = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False
    )

    async with session_factory() as setup_session:
        user = models.User(
            username= 'concurrentTestUser',
            email= 'concurrent@example.com',
            hashed_password= hash_password('oldPassword123'),
            birth_date= date(2000,1,1)
        )

        setup_session.add(user)
        await setup_session.flush()
        await setup_session.commit()
        user_id = user.id

    first_password = 'firstPassword'
    second_password = 'secondPassword'
    
    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    login_response = await client.post(
        '/api/users/token',
        data={
            'username': user.email,
            'password': 'oldPassword123'
        }
    )

    assert login_response.status_code == 200
    access_token = login_response.json()['access_token']
    headers = auth_header(access_token)

    try: 
        responses = await asyncio.gather(
            client.patch(
                '/api/users/me/password',
                headers= headers,
                json={
                    'current_password': 'oldPassword123',
                    'new_password': first_password
                }
            ),
            client.patch(
                '/api/users/me/password',
                headers= headers,
                json={
                    'current_password': 'oldPassword123',
                    'new_password': second_password
                }
            )
        )

        status_codes = sorted(response.status_code for response in responses)
        assert status_codes == [200, 400] or status_codes == [200, 401]

        loser = next(response for response in responses if response.status_code != 200)
        assert loser.json() in (
            {'detail': 'Current password is incorrect.'},
            {'detail': 'Invalid or expire token.'},
        )

        async with session_factory() as verification_session:
            result = await verification_session.execute(
                select(models.User)
                .where(models.User.id == user_id)
            )
            updated_user = result.scalars().one()
            assert updated_user.token_version == 2

            passwords = [
                verify_password(first_password, updated_user.hashed_password),
                verify_password(second_password, updated_user.hashed_password)
            ]
            assert passwords.count(True) == 1

    finally:
        async with session_factory() as cleanup_session:
            result = await cleanup_session.execute(
                select(models.User)
                .where(models.User.id == user_id)
            )
            cleanup_user = result.scalars().first()
            if cleanup_user is not None:
                await cleanup_session.delete(cleanup_user)
                await cleanup_session.commit()


@pytest.mark.anyio
async def test_user_partial_update_success(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        '/api/users/me',
        headers= auth_header(token),
        json={}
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


@pytest.mark.parametrize('field', ['username', 'email', 'birth_date'])
@pytest.mark.anyio
async def test_user_partial_update_null_fields_are_noops(
    client: AsyncClient,
    field: str,
):
    user = await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={field: None},
    )

    assert response.status_code == 200
    data = response.json()
    assert data['username'] == user['username']
    assert data['email'] == user['email']
    assert data['birth_date'] == user['birth_date']


@pytest.mark.anyio
async def test_user_partial_update_malformed_json(client: AsyncClient):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        "/api/users/me",
        headers={
            **auth_header(token),
            "Content-Type": "application/json",
        },
        content='{"username":'
    )

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["type"] == "json_invalid"
    assert error["loc"] == ["body", 12]
    assert error["msg"] == "JSON decode error"
    assert error["ctx"] == {"error": "Expecting value"}


@pytest.mark.anyio
async def test_user_partial_update_duplicate_email_username(client: AsyncClient):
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
    assert 'username' in response.json()['detail'].lower()

    response = await client.patch(
        '/api/users/me',
        headers= headers,
        json={
            'email': 'ExIsTuSeR@eXaMpLe.CoM'
        }
    )

    assert response.status_code == 400
    assert 'email' in response.json()['detail'].lower()

    current_user = await client.get('/api/users/me', headers=headers)
    assert current_user.status_code == 200
    assert current_user.json()['username'] == 'OrginalUser'
    assert current_user.json()['email'] == 'orginaluser@example.com'


@pytest.mark.anyio
async def test_user_partial_update_both_duplicate_fields(client: AsyncClient):
    await create_test_user(client, 'existUser', 'existuser@example.com', 'test1234')
    await create_test_user(client, 'OriginalUser', 'original@example.com', 'test1234')
    token = await login_test_user(client, 'original@example.com', 'test1234')

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={
            'username': 'EXISTUSER',
            'email': 'ExIsTuSeR@eXaMpLe.CoM',
        },
    )

    assert response.status_code == 400
    assert response.json()['detail'] == 'Username already exist.'


@pytest.mark.anyio
async def test_user_partial_update_multiple_invalid_fields(client: AsyncClient):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={
            'username': 'l3',
            'email': 'not-an-email',
            'birth_date': (date.today() + timedelta(days=1)).isoformat(),
        },
    )

    assert response.status_code == 422
    errors = {
        tuple(error['loc']): error
        for error in response.json()['detail']
    }

    assert set(errors) == {
        ('body', 'username'),
        ('body', 'email'),
        ('body', 'birth_date'),
    }
    assert errors[('body', 'username')]['type'] == 'string_too_short'
    assert errors[('body', 'username')]['ctx']['min_length'] == 3
    assert errors[('body', 'email')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['msg'] == (
        'Value error, Birth date cannot be in the future.'
    )

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={
            'username': 'invalidUsernameMustBeMoreThan25Character',
            'email': f'{'x' * 100}@{'y' * 16}.com',
            'birth_date': date(
                date.today().year - settings.maximum_age - 1,
                1,
                1,
            ).isoformat(),
        },
    )

    assert response.status_code == 422
    errors = {
        tuple(error['loc']): error
        for error in response.json()['detail']
    }

    assert set(errors) == {
        ('body', 'username'),
        ('body', 'email'),
        ('body', 'birth_date'),
    }
    assert errors[('body', 'username')]['type'] == 'string_too_long'
    assert errors[('body', 'username')]['ctx']['max_length'] == 25
    assert errors[('body', 'email')]['type'] == 'too_long'
    assert errors[('body', 'email')]['ctx']['max_length'] == 120
    assert errors[('body', 'birth_date')]['type'] == 'value_error'
    assert errors[('body', 'birth_date')]['msg'] == (
        'Value error, Birth date is too old.'
    )


@pytest.mark.anyio
async def test_user_partial_update_same_username_allowed(client: AsyncClient):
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
async def test_user_partial_update_same_email_allowed(client: AsyncClient):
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
async def test_user_partial_update_combined_fields(client: AsyncClient):
    await create_test_user(
        client,
        username='OriginalUser',
        email='original@example.com',
        password='testpass123',
    )
    token = await login_test_user(
        client,
        email='original@example.com',
        password='testpass123',
    )

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={
            'username': 'EditedUser',
            'email': 'EditedUser@example.com',
            'birth_date': '1995-05-10',
        },
    )

    assert response.status_code == 200
    assert response.json()['username'] == 'EditedUser'
    assert response.json()['email'] == 'editeduser@example.com'
    assert response.json()['birth_date'] == '1995-05-10'


@pytest.mark.anyio
async def test_user_partial_update_unauthenticated_error(client: AsyncClient):
    await create_test_user(client)

    response = await client.patch(
            '/api/users/me',
            json={
                'username': 'testUser'
            }
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Authentication required."

    response = await client.patch(
                '/api/users/me',
                headers={'Authorization': 'Bearer Invalid-Token'},
                json={
                'username': 'testUser'
                }
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token."


@pytest.mark.anyio
async def test_user_partial_update_integrity_error_is_returned_as_409(
    client: AsyncClient,
    db_session,
    monkeypatch,
):
    created_user = await create_test_user(client)
    token = await login_test_user(client)
    in_memory_user = await db_session.get(models.User, created_user['id'])
    assert in_memory_user is not None
    original_username = in_memory_user.username
    original_email = in_memory_user.email
    original_birth_date = in_memory_user.birth_date

    async def fail_commit():
        raise IntegrityError(
            'UPDATE',
            {},
            Exception(
                'duplicate key value violates unique constraint '
                '"users_username_key"'
            ),
        )

    monkeypatch.setattr(db_session, 'commit', fail_commit)

    response = await client.patch(
        '/api/users/me',
        headers=auth_header(token),
        json={
            'username': 'RaceUser',
            'email': 'race@example.com',
            'birth_date': '1995-05-10',
        },
    )

    assert response.status_code == 409
    assert 'username' in response.json()['detail'].lower()

    await db_session.refresh(in_memory_user)
    assert in_memory_user.username == original_username
    assert in_memory_user.email == original_email
    assert in_memory_user.birth_date == original_birth_date

    result = await db_session.execute(
        select(models.User).where(models.User.id == created_user['id'])
    )
    persisted_user = result.scalars().one()
    assert persisted_user.username == original_username
    assert persisted_user.email == original_email
    assert persisted_user.birth_date == original_birth_date

    # A rollback should not leave the session unusable.
    usable_result = await db_session.execute(select(models.User).limit(1))
    assert usable_result.scalars().first() is not None


@pytest.mark.anyio
async def test_user_partial_update_unknown_fields(client: AsyncClient):
    await create_test_user(client)
    token = await login_test_user(client)
    headers = auth_header(token)

    response = await client.patch(
        '/api/users/me',
        headers= headers,
        json={
            'unexpected': 'ignored',
        }

    )

    assert response.status_code == 200
    assert 'unexpected' not in response.json()

    response = await client.patch(
        '/api/users/me',
        headers= headers,
        json={
            'username': 'UnknownUser',
            'email': 'UnknownUser@example.com',
            'unexpected': 'ignored',
        }

    )

    assert response.status_code == 200
    assert 'unexpected' not in response.json()


@pytest.mark.parametrize(
    'username',
    [
        ' user',
        'user ',
        'test user',
        '        ',
        'test\tuser',
        'test\nuser',
        'test\x00user',
    ],
)
@pytest.mark.anyio
async def test_user_partial_update_rejects_username_whitespace(client: AsyncClient, username: str):
    await create_test_user(client)
    token = await login_test_user(client)

    response = await client.patch(
        '/api/users/me',
        headers= auth_header(token),
        json={
            'username': username
        }
    )

    assert response.status_code == 422 
    [error] = response.json()['detail']
    assert error['loc'] == ['body', 'username']
    assert error['type'] == 'value_error'


@pytest.mark.anyio
async def test_delete_user_success(client: AsyncClient, db_session):
    user = await create_test_user(client)
    token = await login_test_user(client)
    await create_test_todo(client, token, 'first todo')
    await create_test_todo(client, token, 'second todo')

    db_session.add(
    models.PasswordResetToken(
        user_id=user['id'],
        token_hash=hash_reset_token('test-reset-token'),
        expires_at=datetime.now(UTC) + timedelta(minutes=10))
    )
    await db_session.commit()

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
    assert response.json()['detail'] == 'User not found.'

    result = await db_session.execute(
        select(models.Todo).where(models.Todo.user_id == user['id'])
    )
    assert result.scalars().all() == []

    result = await db_session.execute(
        select(models.PasswordResetToken)
        .where(models.PasswordResetToken.user_id == user['id'])
    )
    assert result.scalars().all() == []


@pytest.mark.anyio
async def test_delete_user_auth_error(client: AsyncClient):
    response = await client.delete(
        '/api/users/me'
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Authentication required.'

    response = await client.delete(
        '/api/users/me',
        headers={'Authorization': 'Bearer Invalid-Token'}
    )

    assert response.status_code == 401
    assert response.json()['detail'] == "Invalid or expire token."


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
async def test_get_user_not_found(client: AsyncClient):
    response = await client.get("/api/users/999999")

    assert response.status_code == 404
    assert response.json()["detail"] == "User not found."


@pytest.mark.anyio
async def test_get_user_non_integer_id(client: AsyncClient):
    response = await client.get('/api/users/Non-integer')

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['msg'] == 'Input should be a valid integer, unable to parse string as an integer'
    assert error['loc'][0] == 'path'


@pytest.mark.parametrize('user_id', [0, -1, 2147483648, 99999999999999])
@pytest.mark.anyio
async def test_get_user_rejects_out_of_range_id(client: AsyncClient, user_id: int):
    response = await client.get(f'/api/users/{user_id}')

    assert response.status_code == 422


@pytest.mark.anyio
async def test_get_user_todos_success(client: AsyncClient):
    user = await create_test_user(client)
    token = await login_test_user(client)

    response = await client.get(f'/api/users/{user['id']}/todos')

    assert response.status_code == 200
    data = response.json()
    assert data['todos'] == []
    assert data['total'] == 0
    assert 'limit' in data
    assert 'skip' in data
    assert 'sort' in data
    assert 'order' in data
    assert data['has_more'] is False

    for i in range(20):
        await create_test_todo(client, token, f'test todo {i}', f'description for todo {i}')

    response = await client.get(f'/api/users/{user['id']}/todos')

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data['todos'], list)
    assert data['total'] == 20
    assert data['limit'] == 10
    assert data['skip'] == 0
    assert data['sort'] == 'date'
    assert data['order'] == 'desc'
    assert data['has_more'] is True

    response = await client.delete(
        '/api/users/me',
        headers= auth_header(token)
    )
    assert response.status_code == 204

    response = await client.get(f'/api/users/{user['id']}/todos')
    assert response.status_code == 404
    assert response.json()['detail'] == 'User not found.'


@pytest.mark.anyio
async def test_get_user_todos_query_boundaries(client: AsyncClient, db_session):
    user = await create_test_user(client)
    token = await login_test_user(client)

    for i in range(30):
        await create_test_todo(client, token, f'test todo {i}', f'description for todo {i}')

    db_result = await db_session.execute(
        select(models.Todo)
        .where(models.Todo.user_id == user['id'])
        .order_by(models.Todo.id.asc())
    )
    todos = db_result.scalars().all()
    assert len(todos) == 30

    base_date = datetime(2024, 1, 1, tzinfo=UTC)
    for i, todo in enumerate(todos):
        todo.date_deployed = base_date + timedelta(days=i % 3)
        todo.priority = i % 3 + 1
        todo.completed = i % 2 == 0
    await db_session.commit()

    date_desc_ids = [todo.id for todo in sorted(
        sorted(todos, key=lambda todo: todo.id),
        key=lambda todo: todo.date_deployed,
        reverse=True,
    )]

    pages = []
    for skip, expected_has_more in ((0, True), (10, True), (20, False)):
        response = await client.get(
            f"/api/users/{user['id']}/todos"
            f"?skip={skip}&limit=10&sort=date&order=desc"
        )
        assert response.status_code == 200
        data = response.json()
        assert data['total'] == 30
        assert data['limit'] == 10
        assert data['skip'] == skip
        assert data['has_more'] is expected_has_more
        pages.extend(data['todos'])

    assert [todo['id'] for todo in pages] == date_desc_ids
    page_ids = [todo['id'] for todo in pages]
    assert len(page_ids) == len(set(page_ids))

    priority_asc_ids = [todo.id for todo in sorted(
        sorted(todos, key=lambda todo: todo.id),
        key=lambda todo: todo.priority,
    )]
    response = await client.get(
        f"/api/users/{user['id']}/todos?limit=25&sort=priority&order=asc"
    )
    assert response.status_code == 200
    data = response.json()
    assert [todo['id'] for todo in data['todos']] == priority_asc_ids[:25]
    assert data['total'] == 30
    assert data['has_more'] is True

    state_desc_ids = [todo.id for todo in sorted(
        sorted(todos, key=lambda todo: todo.id),
        key=lambda todo: todo.completed,
        reverse=True,
    )]
    response = await client.get(
        f"/api/users/{user['id']}/todos?limit=25&sort=state&order=desc"
    )
    assert response.status_code == 200
    data = response.json()
    assert [todo['id'] for todo in data['todos']] == state_desc_ids[:25]

    response = await client.get(
        f"/api/users/{user['id']}/todos?skip=25&limit=10&sort=date&order=desc"
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data['todos']) == 5
    assert data['skip'] + data['limit'] > data['total']
    assert data['has_more'] is False

    response = await client.get(
        f"/api/users/{user['id']}/todos?skip=31&limit=10&sort=date&order=desc"
    )
    assert response.status_code == 200
    data = response.json()
    assert data['todos'] == []
    assert data['skip'] == 31
    assert data['has_more'] is False


@pytest.mark.anyio
async def test_get_user_todos_non_integer_id(client: AsyncClient):

    response = await client.get('/api/users/Non-integer/todos')

    assert response.status_code == 422
    [error] = response.json()['detail']
    assert error['msg'] == 'Input should be a valid integer, unable to parse string as an integer'
    assert error['loc'][0] == 'path'


@pytest.mark.anyio
async def test_get_user_todos_invalid_query(client: AsyncClient):
    response = await client.get('/api/users/1/todos?skip=-1&limit=0&sort=invalid-method&order=invalid-method')

    assert response.status_code == 422
    errors = response.json()['detail']
    errors_by_query = {tuple(error['loc']): error for error in errors}

    assert set(errors_by_query) == {
        ('query', 'skip'),
        ('query', 'limit'),
        ('query', 'sort'),
        ('query', 'order')
    }
    assert errors_by_query[('query', 'skip')]['type'] == 'greater_than_equal'
    assert errors_by_query[('query', 'limit')]['type'] == 'greater_than_equal'
    assert errors_by_query[('query', 'sort')]['type'] == 'literal_error'
    assert errors_by_query[('query', 'order')]['type'] == 'literal_error'
    assert errors_by_query[('query', 'skip')]['ctx'] == {'ge': 0}
    assert errors_by_query[('query', 'limit')]['ctx'] == {'ge': 1}
    assert errors_by_query[('query', 'sort')]['ctx'] == {'expected': "'date', 'priority' or 'state'"}
    assert errors_by_query[('query', 'order')]['ctx'] == {'expected': "'asc' or 'desc'"}

    response = await client.get('/api/users/1/todos?skip=2147483648&limit=26')

    assert response.status_code == 422
    errors_by_query = {tuple(error['loc']): error for error in response.json()['detail']}

    assert set(errors_by_query) == {
        ('query', 'skip'),
        ('query', 'limit')
    }
    assert errors_by_query[('query', 'skip')]['type'] == 'less_than_equal'
    assert errors_by_query[('query', 'limit')]['type'] == 'less_than_equal'
    assert errors_by_query[('query', 'skip')]['ctx'] == {'le': 2147483647}
    assert errors_by_query[('query', 'limit')]['ctx'] == {'le': 25}


@pytest.mark.parametrize('user_id', [0, -1, 2147483648, 99999999999999])
@pytest.mark.anyio
async def test_get_user_todos_rejects_out_of_range_id(client: AsyncClient, user_id: int):
    response = await client.get(f'/api/users/{user_id}/todos')

    assert response.status_code == 422