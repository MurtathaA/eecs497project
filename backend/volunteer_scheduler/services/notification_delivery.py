"""Backend-only SMTP/Twilio adapters. Never log provider bodies or credentials."""
import base64
import json
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from flask import current_app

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
    c = current_app.config
    live = c['NOTIFICATION_MODE'] == 'live'
    email = bool(c['SMTP_HOST'] and valid_email(c['SMTP_FROM_EMAIL'])
                 and all(ord(ch) >= 32 and ord(ch) != 127 for ch in c['SMTP_FROM_NAME']))
    sms = bool(re.fullmatch(r'AC[0-9a-fA-F]{32}', c['TWILIO_ACCOUNT_SID'])
               and c['TWILIO_AUTH_TOKEN'] and PHONE.fullmatch(c['TWILIO_FROM_NUMBER']))
    return {channel: {'mode': 'live' if live and configured else 'simulation',
                      'configured': configured,
                      'label': 'Available · real delivery' if live and configured else 'Simulated · no real messages'}
            for channel, configured in [('email', email), ('sms', sms)]}


def result(status, detail, provider_id=None):
    return {'status': status, 'detail': detail, 'provider_id': provider_id}


def smtp_send(delivery):
    c = current_app.config
    message = EmailMessage()
    message['From'] = formataddr((c['SMTP_FROM_NAME'], c['SMTP_FROM_EMAIL']))
    message['To'] = delivery.destination
    message['Subject'] = delivery.subject
    # Stable identifier helps operators reconcile ambiguous SMTP results.
    message['Message-ID'] = f'<{delivery.id}@{c["SMTP_FROM_EMAIL"].split("@")[-1]}>'
    message.set_content(delivery.message)
    smtp, handed_off = None, False
    try:
        if c['SMTP_TLS'] == 'ssl':
            smtp = smtplib.SMTP_SSL(c['SMTP_HOST'], c['SMTP_PORT'], timeout=5, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(c['SMTP_HOST'], c['SMTP_PORT'], timeout=5)
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
        if c['SMTP_USERNAME']:
            smtp.login(c['SMTP_USERNAME'], c['SMTP_PASSWORD'])
        handed_off = True
        refused = smtp.send_message(message)
        if refused:
            return result('failed', 'SMTP rejected the recipient.')
        return result('accepted', 'SMTP accepted the message; delivery is not confirmed.', message['Message-ID'])
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
        return result('failed', 'SMTP explicitly rejected the message.')
    except Exception:
        return result('uncertain' if handed_off else 'failed',
                      'SMTP result is uncertain; reconcile with the provider before composing another message.' if handed_off
                      else 'SMTP connection, TLS, or authentication failed.')
    finally:
        if smtp is not None:
            try:
                smtp.close()
            except Exception:
                pass


def twilio_request(path, body=None):
    c = current_app.config
    secret = base64.b64encode(f'{c["TWILIO_ACCOUNT_SID"]}:{c["TWILIO_AUTH_TOKEN"]}'.encode()).decode()
    request = Request(f'https://api.twilio.com/2010-04-01/Accounts/{c["TWILIO_ACCOUNT_SID"]}/{path}.json',
                      data=urlencode(body).encode() if body is not None else None,
                      headers={'Authorization': f'Basic {secret}', 'Content-Type': 'application/x-www-form-urlencoded'})
    # Fixed HTTPS host; redirects must never forward provider credentials.
    from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    with build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context())).open(request, timeout=5) as response:
        return json.loads(response.read(65536))


def twilio_send(delivery):
    try:
        data = twilio_request('Messages', {'To': delivery.destination, 'From': current_app.config['TWILIO_FROM_NUMBER'],
                                          'Body': delivery.message})
        sid = data.get('sid', '')
        if not re.fullmatch(r'SM[0-9a-fA-F]{32}', sid):
            return result('uncertain', 'SMS provider returned an unrecognized acceptance result.')
        return result('accepted', 'SMS provider accepted the message; delivery is not confirmed.', sid)
    except HTTPError as error:
        if 400 <= error.code < 500:
            try:
                code = json.loads(error.read(65536)).get('code')
            except Exception:
                code = None
            if code == 21610:
                return result('blocked', 'SMS recipient opted out; SMS consent has been disabled.')
            return result('failed', f'SMS provider rejected the request (HTTP {error.code}).')
        return result('uncertain', 'SMS provider result is uncertain; check the provider before composing another message.')
    except Exception:
        return result('uncertain', 'SMS connection result is uncertain; check the provider before composing another message.')


def deliver(delivery):
    if delivery.mode == 'simulation':
        return result('simulated', 'Simulated only. No email or SMS was sent.')
    if capabilities()[delivery.channel]['mode'] != 'live':
        return result('failed', 'Real delivery is no longer configured. No simulated substitute was sent.')
    return smtp_send(delivery) if delivery.channel == 'email' else twilio_send(delivery)


def sms_status(provider_id):
    if not re.fullmatch(r'SM[0-9a-fA-F]{32}', provider_id or ''):
        return None
    try:
        data = twilio_request(f'Messages/{provider_id}')
        if data.get('sid') != provider_id:
            return None
        status = data.get('status')
        if status == 'delivered':
            return result('delivered', 'SMS provider confirmed delivery.', provider_id)
        if status in {'failed', 'undelivered', 'canceled'}:
            return result('failed', 'SMS provider confirmed non-delivery.', provider_id)
    except Exception:
        pass
    return None
