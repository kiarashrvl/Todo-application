from datetime import UTC, datetime, timedelta

import jwt
import pytest

from auth import verify_access_token
from config import settings

SECRET = settings.secret_key.get_secret_value()


def valid_claims() -> dict:
    now = datetime.now(UTC)
    return {
        'sub': '1',
        'token_version': 1,
        'iat': now,
        'exp': now + timedelta(minutes=5),
    }


def encode(payload, key=SECRET, algorithm=None) -> str:
    return jwt.encode(
        payload,
        key,
        algorithm=algorithm or settings.algorithm,
    )


@pytest.mark.parametrize('claim', ['sub', 'exp', 'iat', 'token_version'])
def test_missing_required_claim(claim):
    payload = valid_claims()
    del payload[claim]

    token = encode(payload)

    assert verify_access_token(token) is None


def test_expired_token():
    payload = valid_claims()
    payload['exp'] = datetime.now(UTC) - timedelta(seconds=1)

    token = encode(payload)

    assert verify_access_token(token) is None


def test_token_signed_with_wrong_key():
    token = encode(valid_claims(), key='w' * 64)

    assert verify_access_token(token) is None


def test_token_using_disallowed_algorithm():
    token = encode(valid_claims(), key='h' * 64, algorithm='HS512')

    assert verify_access_token(token) is None


@pytest.mark.parametrize(
    'token',
    [
        '',
        'not-a-jwt',
        'header.payload',
    ],
)
def test_malformed_token(token):
    assert verify_access_token(token) is None


@pytest.mark.anyio
async def test_expired_token_is_rejected(client):
    payload = {
        'sub': '1',
        'token_version': 1,
        'iat': datetime.now(UTC),
        'exp': datetime.now(UTC) - timedelta(seconds=1),
    }
    expired_token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f'Bearer {expired_token}'},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'


@pytest.mark.anyio
async def test_future_iat_is_rejected(client):
    payload = {
        'sub': '1',
        'token_version': 1,
        'iat': datetime.now(UTC) + timedelta(minutes=5),
        'exp': datetime.now(UTC) + timedelta(minutes=5),
    }
    future_token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f'Bearer {future_token}'},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'


@pytest.mark.anyio
async def test_malformed_iat_is_rejected(client):
    payload = {
        'sub': '1',
        'token_version': 1,
        'iat': 'not-a-timestamp',
        'exp': datetime.now(UTC) + timedelta(minutes=5),
    }
    malformed_token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )

    response = await client.get(
        '/api/users/me',
        headers={'Authorization': f'Bearer {malformed_token}'},
    )

    assert response.status_code == 401
    assert response.json()['detail'] == 'Invalid or expire token.'