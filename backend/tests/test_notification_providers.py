"""External delivery was deliberately retired: no configuration may enable it."""
from types import SimpleNamespace
import socket
import pytest
from volunteer_scheduler.services import notification_delivery as adapter


def envelope(channel='email',mode='live'):
    return SimpleNamespace(id='legacy-delivery',channel=channel,mode=mode,destination='private@example.invalid',subject='private',message='private')


@pytest.fixture
def configured(app,monkeypatch):
    # Even obsolete environment/configuration from older deployments cannot send.
    app.config.update(NOTIFICATION_MODE='live',SMTP_HOST='smtp.example.invalid',SMTP_PORT=587,
        SMTP_USERNAME='private-user',SMTP_PASSWORD='private-secret',SMTP_FROM_EMAIL='sender@example.invalid',
        TWILIO_ACCOUNT_SID='AC'+'1'*32,TWILIO_AUTH_TOKEN='private-token',TWILIO_FROM_NUMBER='+15550100100')
    def forbidden(*a,**kw):pytest.fail('External messaging attempted a network connection')
    monkeypatch.setattr(socket,'create_connection',forbidden)
    with app.app_context():yield app


@pytest.mark.parametrize('channel',['email','sms'])
def test_obsolete_live_configuration_cannot_enable_delivery(configured,channel,caplog):
    capabilities=adapter.capabilities()[channel]
    assert capabilities['disabled'] and not capabilities['configured'] and capabilities['mode']=='simulation'
    result=adapter.deliver(envelope(channel))
    assert result['status']=='failed' and result['provider_id'] is None
    assert 'disabled' in result['detail']
    assert 'private-secret' not in caplog.text and 'private-token' not in caplog.text


@pytest.mark.parametrize('entrypoint',['smtp_send','twilio_send'])
def test_legacy_entrypoints_are_also_disabled(configured,entrypoint):
    assert getattr(adapter,entrypoint)(envelope())['status']=='failed'


@pytest.mark.parametrize('identity',[None,'SM'+'2'*32,'../../secrets'])
def test_sms_status_never_polls_a_provider(configured,identity):assert adapter.sms_status(identity) is None


def test_obsolete_twilio_request_is_explicitly_disabled(configured):
    with pytest.raises(RuntimeError,match='disabled'):adapter.twilio_request('Messages',{'Body':'private'})


@pytest.mark.parametrize('channel',['email','sms'])
def test_legacy_simulations_remain_explicitly_labeled(configured,channel):
    result=adapter.deliver(envelope(channel,'simulation'))
    assert result['status']=='simulated' and result['provider_id'] is None
    assert result['detail']=='Simulated only. No email or SMS was sent.'
