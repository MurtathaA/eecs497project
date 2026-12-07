"""Render proxy boundary, fail-closed readiness and pre-worker migration behavior."""
import os
from pathlib import Path
import subprocess
import pytest
from flask import jsonify, request
from volunteer_scheduler import create_app
from volunteer_scheduler.config import load_config
from volunteer_scheduler.extensions import db, limiter

ROOT=Path(__file__).resolve().parents[2]


def production_config():
    return {'APP_ENV':'production','SECRET_KEY':'test-only-production-secret-'+'x'*32,
        'RATELIMIT_STORAGE_URI':'redis://localhost:6379/0',
        'PUBLIC_ORIGIN':'https://desk.example.test',
        'TRUSTED_HOSTS':['api.example.test','desk.example.test'],'TRUST_PROXY':True,
        'SESSION_COOKIE_SECURE':True,'SESSION_COOKIE_NAME':'__Host-volunteer_desk_session'}


def test_render_database_url_preserves_credentials_without_connecting(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('SECRET_KEY','x'*40)
    monkeypatch.setenv('RENDER_EXTERNAL_HOSTNAME','api.example.test')
    monkeypatch.setenv('PUBLIC_ORIGIN','https://desk.example.test')
    monkeypatch.setenv('RATELIMIT_STORAGE_URI','redis://private-store:6379')
    monkeypatch.setenv('SQLALCHEMY_DATABASE_URI','postgres://user:test%40only@private-db/db?sslmode=require')
    app=create_app()
    assert app.config['SQLALCHEMY_DATABASE_URI']=='postgresql+psycopg://user:test%40only@private-db/db?sslmode=require'
    with app.app_context():
        assert db.engine.url.drivername=='postgresql+psycopg'
        assert db.engine.pool.size()==2
        db.engine.dispose()
    monkeypatch.setenv('SQLALCHEMY_DATABASE_URI','sqlite:///:memory:')
    with pytest.raises(ValueError,match='PostgreSQL'):create_app()


def test_static_proxy_preserves_strict_csrf_secure_host_cookie_and_client_ip():
    app=create_app({'TESTING':True,**production_config()})
    @app.post('/api/proxy-test')
    def proxy_test():return jsonify(host=request.host,secure=request.is_secure,ip=request.remote_addr)
    client=app.test_client()
    headers={'X-Forwarded-Proto':'https','X-Forwarded-For':'192.0.2.99, 198.51.100.25','X-Forwarded-Host':'evil.invalid'}
    token=client.get('/api/auth/csrf',base_url='http://api.example.test',headers=headers)
    cookie=token.headers['Set-Cookie']
    assert cookie.startswith('__Host-') and all(part in cookie for part in ('Secure','HttpOnly','SameSite=Lax','Path=/')) and 'Domain=' not in cookie
    unsafe={**headers,'Origin':'https://desk.example.test','Referer':'https://desk.example.test/','X-CSRFToken':token.json['csrf_token']}
    result=client.post('/api/proxy-test',base_url='http://api.example.test',headers=unsafe,json={})
    assert result.status_code==200,result.json
    assert result.json=={'host':'desk.example.test','secure':True,'ip':'198.51.100.25'}
    assert result.headers['Cache-Control']=='no-store'
    assert result.headers['Strict-Transport-Security']=='max-age=31536000'
    assert 'Access-Control-Allow-Origin' not in result.headers
    for changes in [{'Origin':'https://evil.invalid'}, {'Referer':'https://evil.invalid/'}, {'X-CSRFToken':'bad'}]:
        assert client.post('/api/proxy-test',base_url='http://api.example.test',headers={**unsafe,**changes},json={}).status_code==403
    assert client.get('/api/health',base_url='http://api.example.test').status_code==400
    assert client.get('/api/health',base_url='http://evil.invalid',headers=headers).status_code==400


def test_production_refuses_invalid_public_origin():
    for origin in ['http://desk.example.test','https://desk.example.test/path','https://user:secret@desk.example.test','https://desk.example.test:444']:
        with pytest.raises(ValueError,match='PUBLIC_ORIGIN'):
            create_app({'TESTING':True,**production_config(),'PUBLIC_ORIGIN':origin})


def test_readiness_requires_schema_and_working_rate_limit_store(app,monkeypatch):
    client=app.test_client()
    assert client.get('/api/health').status_code==200
    assert client.get('/api/ready').status_code==503
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code==0
    assert client.get('/api/ready').json=={'status':'ready'}
    with app.app_context():monkeypatch.setattr(limiter.storage,'check',lambda:False)
    result=client.get('/api/ready')
    assert result.status_code==503 and result.json=={'status':'unavailable'}
    assert client.get('/api/health').status_code==200


@pytest.mark.parametrize('exit_code',[0,7])
def test_startup_migrates_once_before_gunicorn_and_aborts_on_failure(tmp_path,exit_code):
    bindir=tmp_path/'bin';bindir.mkdir();log=tmp_path/'calls'
    python=bindir/'python';python.write_text('#!/bin/sh\nprintf "migration\\n" >> "$DEPLOY_TEST_LOG"\nexit "$DEPLOY_TEST_EXIT"\n');python.chmod(0o700)
    gunicorn=bindir/'gunicorn';gunicorn.write_text('#!/bin/sh\nprintf "gunicorn\\n" >> "$DEPLOY_TEST_LOG"\n');gunicorn.chmod(0o700)
    result=subprocess.run(['bash','scripts/render-start.sh'],cwd=ROOT/'backend',env={**os.environ,'PATH':str(bindir)+':'+os.environ['PATH'],'DEPLOY_TEST_LOG':str(log),'DEPLOY_TEST_EXIT':str(exit_code)},capture_output=True,text=True)
    assert result.returncode==exit_code
    assert log.read_text().splitlines()==(['migration','gunicorn'] if exit_code==0 else ['migration'])


@pytest.mark.parametrize('path', ['/api/auth/login', '/api/auth/register'])
def test_redis_outage_blocks_authentication_without_memory_fallback(monkeypatch, path):
    app=create_app({'TESTING':True,**production_config()})
    app.config['TESTING']=False
    with app.app_context():
        def unavailable(*args,**kwargs):raise RuntimeError('Rate-limit store unavailable')
        monkeypatch.setattr(limiter.storage,'incr',unavailable)
    client=app.test_client()
    headers={'X-Forwarded-Proto':'https','Origin':'https://desk.example.test','Referer':'https://desk.example.test/'}
    token=client.get('/api/auth/csrf',base_url='http://api.example.test',headers=headers).json['csrf_token']
    response=client.post(path,base_url='http://api.example.test',headers={**headers,'X-CSRFToken':token},json={'email':'test@example.invalid','password':'test-only-password'})
    assert response.status_code==500
    assert response.json=={'error':'internal_server_error','message':'An unexpected error occurred.'}
    assert app.config['RATELIMIT_SWALLOW_ERRORS'] is False
    assert app.config['RATELIMIT_IN_MEMORY_FALLBACK_ENABLED'] is False
