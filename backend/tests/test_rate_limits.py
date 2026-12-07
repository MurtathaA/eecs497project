import pytest
from volunteer_scheduler import create_app


def test_login_limits_are_generic_and_csrf_stays_required(app):
    app.config['LOGIN_RATE_LIMIT'] = '2 per minute'
    client = app.test_client()
    # Invalid CSRF is rejected before the limiter; the database is never consulted.
    for _ in range(3):
        assert client.post('/api/auth/login', json={}).status_code == 403
    token = client.get('/api/auth/csrf').json['csrf_token']
    for _ in range(2):
        assert client.post('/api/auth/login', json={}, headers={'X-CSRFToken': token}).status_code == 400
    response = client.post('/api/auth/login', json={'email': 'unknown@example.org', 'password': 'anything'}, headers={'X-CSRFToken': token})
    assert response.status_code == 429
    assert response.json['error'] == 'too_many_requests'
    assert 'Retry-After' in response.headers
    # Independent client IP, same limit policy regardless of identity.
    assert client.post('/api/auth/login', json={}, headers={'X-CSRFToken': token}, environ_overrides={'REMOTE_ADDR': '192.0.2.10'}).status_code == 400
    assert client.get('/api/auth/csrf').status_code == 200


@pytest.mark.parametrize('store', ['memory://', '', 'memcached://localhost:11211'])
def test_production_rejects_unshared_login_counters(monkeypatch, store):
    monkeypatch.setenv('APP_ENV', 'production')
    monkeypatch.setenv('SECRET_KEY', 'test-only-production-secret-at-least-32-characters')
    monkeypatch.setenv('RATELIMIT_STORAGE_URI', store)
    with pytest.raises(ValueError, match='Redis'):
        create_app({'TESTING': True})


def test_development_needs_no_redis(app):
    assert app.config['RATELIMIT_STORAGE_URI'] == 'memory://'
    assert app.config['RATELIMIT_IN_MEMORY_FALLBACK_ENABLED'] is False
    assert app.config['RATELIMIT_SWALLOW_ERRORS'] is False


def test_zero_authentication_limit_is_rejected():
    with pytest.raises(ValueError, match='positive'):
        create_app({'TESTING': True, 'LOGIN_RATE_LIMIT': '0 per minute'})


def test_registration_limits_cover_all_attempts_and_are_independent_of_login(app):
    app.config['REGISTRATION_RATE_LIMIT'] = '2 per minute'
    client = app.test_client()
    for _ in range(3):
        assert client.post('/api/auth/register', json={}).status_code == 403
    token = client.get('/api/auth/csrf').json['csrf_token']
    headers = {'X-CSRFToken': token}
    for _ in range(2):
        assert client.post('/api/auth/register', json={}, headers=headers).status_code == 422
    result = client.post('/api/auth/register', json={}, headers=headers)
    assert result.status_code == 429 and result.json['error'] == 'too_many_requests'
    assert 'Retry-After' in result.headers
    # Account/email and untrusted forwarding headers cannot bypass an IP's limit.
    assert client.post('/api/auth/register', json={'email': 'another@example.org'},
                       headers={**headers, 'X-Forwarded-For': '192.0.2.10'}).status_code == 429
    assert client.post('/api/auth/register', json={}, headers=headers,
                       environ_overrides={'REMOTE_ADDR': '192.0.2.10'}).status_code == 422
    assert client.post('/api/auth/login', json={}, headers=headers).status_code == 400


def test_zero_registration_limit_is_rejected():
    with pytest.raises(ValueError, match='REGISTRATION_RATE_LIMIT.*positive'):
        create_app({'TESTING': True, 'REGISTRATION_RATE_LIMIT': '0 per minute'})


def test_failed_credentials_and_successes_share_the_same_counter(app):
    from volunteer_scheduler.extensions import db
    from volunteer_scheduler.models import User
    app.config['LOGIN_RATE_LIMIT'] = '2 per minute'
    assert app.test_cli_runner().invoke(args=['db', 'upgrade']).exit_code == 0
    with app.app_context():
        user = User(email='rate@example.invalid', display_name='Rate test')
        user.set_password('A test-only rate-limit passphrase')
        db.session.add(user)
        db.session.commit()
    client = app.test_client()
    token = client.get('/api/auth/csrf').json['csrf_token']
    for email in ['rate@example.invalid', 'unknown@example.invalid']:
        response = client.post('/api/auth/login', json={'email': email, 'password': 'wrong'}, headers={'X-CSRFToken': token})
        assert response.status_code == 401
        assert response.json['error'] == 'invalid_credentials'
    response = client.post('/api/auth/login', json={'email': 'rate@example.invalid', 'password': 'A test-only rate-limit passphrase'}, headers={'X-CSRFToken': token})
    assert response.status_code == 429
