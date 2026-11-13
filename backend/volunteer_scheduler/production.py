"""Explicit Render proxy boundary without trusting forwarded host headers."""
from urllib.parse import urlsplit
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.wsgi import get_host
from werkzeug.exceptions import SecurityError
from werkzeug.wrappers import Response


class PublicOrigin:
    """Use a configured browser-facing host for strict CSRF referrer validation.

    Render's public rewrite may send the API's Host with the frontend's Origin.
    Validate the incoming Host first, then use the fixed public host. Never derive
    the canonical host from X-Forwarded-Host or a request parameter.
    """
    def __init__(self, app, origin, trusted_hosts):
        self.app = app
        self.host = urlsplit(origin).netloc
        self.trusted_hosts = trusted_hosts

    def __call__(self, environ, start_response):
        try:
            get_host(environ, trusted_hosts=self.trusted_hosts)
        except SecurityError:
            return Response('Invalid host.', status=400)(environ, start_response)
        environ['HTTP_HOST'] = self.host
        return self.app(environ, start_response)


def init_production(app):
    if app.config['APP_ENV'] != 'production':
        return
    app.logger.setLevel('INFO')
    if app.config['PUBLIC_ORIGIN']:
        app.wsgi_app = PublicOrigin(app.wsgi_app, app.config['PUBLIC_ORIGIN'], app.config['TRUSTED_HOSTS'])
    if app.config['TRUST_PROXY']:
        # Only deploy behind Render's edge. Do not trust client-supplied host/port/prefix.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)
