"""Actual adapter request construction with mocked SMTP/HTTPS transports only."""
import json
import smtplib
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs

import pytest
from volunteer_scheduler.services import notification_delivery as adapter


def envelope(channel='email'):
    return SimpleNamespace(id='test-delivery',channel=channel,mode='live',destination='recipient@example.invalid' if channel=='email' else '+15550100101',subject='Test subject',message='Test message')


@pytest.fixture
def configured(app):
    app.config.update(NOTIFICATION_MODE='live',SMTP_HOST='smtp.example.invalid',SMTP_PORT=587,SMTP_TLS='starttls',
        SMTP_FROM_EMAIL='sender@example.invalid',SMTP_FROM_NAME='Volunteer Desk',SMTP_USERNAME='test-user',SMTP_PASSWORD='test-secret',
        TWILIO_ACCOUNT_SID='AC'+'1'*32,TWILIO_AUTH_TOKEN='test-token',TWILIO_FROM_NUMBER='+15550100100')
    with app.app_context():
        yield app


def test_smtp_starttls_authentication_and_acceptance(configured,monkeypatch,caplog):
    calls=[]
    class SMTP:
        def __init__(self,host,port,timeout): calls.append(('connect',host,port,timeout))
        def ehlo(self): calls.append(('ehlo',))
        def starttls(self,context): calls.append(('tls',context.check_hostname))
        def login(self,user,password): calls.append(('login',user,password))
        def send_message(self,message):
            assert message['Subject']=='Test subject' and message['To']=='recipient@example.invalid'
            assert message['Message-ID']=='<test-delivery@example.invalid>'
            assert 'Test message' in message.get_content()
            calls.append(('message',)); return {}
        def close(self): calls.append(('close',))
    monkeypatch.setattr(adapter.smtplib,'SMTP',SMTP)
    result=adapter.deliver(envelope())
    assert result['status']=='accepted' and 'not confirmed' in result['detail']
    assert ('tls',True) in calls and ('login','test-user','test-secret') in calls
    assert 'test-secret' not in caplog.text and 'recipient@example.invalid' not in caplog.text


def test_smtp_tls_failure_rejection_and_ambiguous_handoff(configured,monkeypatch):
    class SMTP:
        def __init__(self,*args,**kwargs): pass
        def ehlo(self): pass
        def starttls(self,**kwargs): pass
        def login(self,*args): pass
        def send_message(self,message): raise smtplib.SMTPRecipientsRefused({'private':(550,b'private provider data')})
        def close(self): pass
    monkeypatch.setattr(adapter.smtplib,'SMTP',SMTP)
    assert adapter.smtp_send(envelope())['status']=='failed'
    def interrupted(self,message): raise TimeoutError('secret or message body')
    monkeypatch.setattr(SMTP,'send_message',interrupted)
    assert adapter.smtp_send(envelope())['status']=='uncertain'
    def connection(*args,**kwargs): raise OSError('test-secret')
    monkeypatch.setattr(adapter.smtplib,'SMTP',connection)
    result=adapter.smtp_send(envelope())
    assert result['status']=='failed' and 'test-secret' not in result['detail']


def test_smtp_ssl_transport_is_supported(configured,monkeypatch):
    configured.config.update(SMTP_TLS='ssl',SMTP_PORT=465,SMTP_USERNAME='')
    class SMTP:
        def __init__(self,host,port,timeout,context): assert port==465 and context.check_hostname
        def send_message(self,message): return {}
        def close(self): pass
    monkeypatch.setattr(adapter.smtplib,'SMTP_SSL',SMTP)
    assert adapter.smtp_send(envelope())['status']=='accepted'


def test_twilio_https_request_and_confirmed_delivery_poll(configured,monkeypatch,caplog):
    sid='SM'+'2'*32
    class Response:
        def __init__(self,data): self.data=data
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,limit): return json.dumps(self.data).encode()
    class Opener:
        def open(self,request,timeout):
            assert request.full_url.startswith('https://api.twilio.com/2010-04-01/Accounts/AC')
            assert request.get_header('Authorization').startswith('Basic ')
            assert timeout==5
            if request.data:
                values=parse_qs(request.data.decode())
                assert values=={'To':['+15550100101'],'From':['+15550100100'],'Body':['Test message']}
                return Response({'sid':sid,'status':'queued'})
            return Response({'sid':sid,'status':'delivered'})
    import urllib.request
    monkeypatch.setattr(urllib.request,'build_opener',lambda *args:Opener())
    accepted=adapter.twilio_send(envelope('sms'))
    assert accepted['status']=='accepted' and accepted['provider_id']==sid
    assert adapter.sms_status(sid)['status']=='delivered'
    assert adapter.sms_status('../../secrets') is None
    assert 'test-token' not in caplog.text and 'Test message' not in caplog.text


@pytest.mark.parametrize('http_status,code,expected',[(400,21211,'failed'),(400,21610,'blocked'),(500,None,'uncertain')])
def test_twilio_errors_are_sanitized_and_optout_is_recognized(configured,monkeypatch,http_status,code,expected):
    def fail(*args,**kwargs):
        raise HTTPError('https://api.twilio.com/private',http_status,'private error',{},BytesIO(json.dumps({'code':code,'message':'test-token recipient private'}).encode()))
    monkeypatch.setattr(adapter,'twilio_request',fail)
    result=adapter.twilio_send(envelope('sms'))
    assert result['status']==expected and 'test-token' not in result['detail'] and 'private' not in result['detail']


def test_simulation_and_missing_configuration_never_use_transports(app,monkeypatch):
    def unexpected(*args,**kwargs): pytest.fail('External transport invoked')
    monkeypatch.setattr(adapter,'smtp_send',unexpected)
    monkeypatch.setattr(adapter,'twilio_send',unexpected)
    with app.app_context():
        assert all(v['mode']=='simulation' for v in adapter.capabilities().values())
        for channel in ['email','sms']:
            value=envelope(channel);value.mode='simulation'
            assert adapter.deliver(value)['status']=='simulated'
        app.config.update(NOTIFICATION_MODE='live',SMTP_HOST='',TWILIO_ACCOUNT_SID='')
        assert all(v['mode']=='simulation' for v in adapter.capabilities().values())
        assert adapter.deliver(envelope())['status']=='failed'
