"""External messaging permanently disabled; retain safe legacy preview history."""
import re

EMAIL = re.compile(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*")
PHONE = re.compile(r'\+[1-9][0-9]{7,14}')


def valid_email(value):
    if not isinstance(value, str) or len(value) > 320 or not EMAIL.fullmatch(value):
        return False
    local, domain = value.split('@')
    return bool(len(local) <= 64 and len(domain) <= 253 and '..' not in value and not local.startswith('.')
                and not local.endswith('.') and all(len(label) <= 63 and not label.startswith('-')
                and not label.endswith('-') for label in domain.split('.')))


def capabilities():
    return {channel: {'mode':'simulation','configured':False,'disabled':True,
                      'label':'Disabled · legacy simulations only; no real messages'} for channel in ['email','sms']}


def result(status,detail,provider_id=None):
    return {'status':status,'detail':detail,'provider_id':provider_id}


def smtp_send(delivery):
    return result('failed','Email delivery is disabled. No message was sent.')


def twilio_send(delivery):
    return result('failed','SMS delivery is disabled. No message was sent.')


def twilio_request(*args,**kwargs):
    raise RuntimeError('External messaging is disabled.')


def deliver(delivery):
    if delivery.mode=='simulation':
        return result('simulated','Simulated only. No email or SMS was sent.')
    return result('failed','External email and SMS delivery is disabled. No message was sent.')


def sms_status(provider_id):
    return None
