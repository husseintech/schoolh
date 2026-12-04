"""Firebase Cloud Messaging delivery for the Android app (HTTP v1 API)."""
import base64
import json
import logging
import time

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

PREFIX = 'fcm:'  # how app device tokens are stored in PushSubscription.endpoint
TOKEN_URL = 'https://oauth2.googleapis.com/token'
SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
_cache = {'token': None, 'expires': 0, 'email': None}


def _account():
    try:
        data = json.loads(settings.FIREBASE_SERVICE_ACCOUNT or '')
        if all(data.get(k) for k in ('project_id', 'client_email', 'private_key')):
            return data
    except (ValueError, AttributeError):
        pass
    return None


def configured():
    return _account() is not None


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=')


def access_token(account):
    now = int(time.time())
    if _cache['email'] == account['client_email'] and _cache['expires'] > now + 60:
        return _cache['token']
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    claims = {'iss': account['client_email'], 'scope': SCOPE, 'aud': TOKEN_URL, 'iat': now, 'exp': now + 3600}
    signing = _b64(b'{"alg":"RS256","typ":"JWT"}') + b'.' + _b64(json.dumps(claims).encode())
    key = serialization.load_pem_private_key(account['private_key'].encode(), password=None)
    assertion = signing + b'.' + _b64(key.sign(signing, padding.PKCS1v15(), hashes.SHA256()))
    response = requests.post(TOKEN_URL, data={
        'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': assertion.decode()}, timeout=5)
    response.raise_for_status()
    body = response.json()
    _cache.update(token=body['access_token'], expires=now + int(body.get('expires_in', 3600)),
                  email=account['client_email'])
    return _cache['token']


def message(token, data):
    return {'message': {
        'token': token,
        'notification': {'title': data['title'], 'body': data['body']},
        'data': {'id': str(data['id'] or ''), 'url': data['url']},
        'android': {
            'priority': 'HIGH',
            'notification': {
                'channel_id': 'school_alerts', 'sound': 'school_chime',
                'tag': f"n{data['id']}", 'notification_count': data['count'],
            },
        },
    }}


def sender():
    """Return a function sending one (endpoint, data) job; it returns the endpoint if the device is gone."""
    account = _account()
    bearer = access_token(account)
    url = f"https://fcm.googleapis.com/v1/projects/{account['project_id']}/messages:send"

    def send(job):
        endpoint, data = job
        try:
            response = requests.post(url, json=message(endpoint[len(PREFIX):], data),
                                     headers={'Authorization': f'Bearer {bearer}'}, timeout=5)
            if response.status_code == 404 or 'UNREGISTERED' in response.text:
                return endpoint
            if response.status_code >= 400:
                logger.warning('fcm failed status=%s', response.status_code)
        except Exception:
            logger.warning('fcm failed', exc_info=True)
        return None

    return send
