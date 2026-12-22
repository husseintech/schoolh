import os
import json
from concurrent.futures import ThreadPoolExecutor

import requests
from django.utils import timezone

from .models import GoogleDriveToken

GOOGLE_AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
# This Vercel alias is the callback registered in Google Cloud. Vercel safely
# redirects it to the canonical schoolhh domain while preserving OAuth state.
DEFAULT_REDIRECT_URI = 'https://schoolh-bay.vercel.app/open-learning/google-drive/callback/'
DRIVE_FILE_SCOPE = 'https://www.googleapis.com/auth/drive.file'
DRIVE_SCOPES = [DRIVE_FILE_SCOPE]
APP_ROOT_FOLDER_NAME = 'SchoolH Learning Resources'


class GoogleDriveError(RuntimeError):
    """A safe, user-facing category for Google Drive request failures."""


class GoogleDriveAuthError(GoogleDriveError):
    """The saved Google authorization can no longer be used."""


class GoogleDriveService:
    def __init__(self):
        self.client_id = os.getenv('GOOGLE_CLIENT_ID', '')
        self.client_secret = os.getenv('GOOGLE_CLIENT_SECRET', '')
        self.redirect_uri = os.getenv('GOOGLE_OAUTH_REDIRECT_URI', DEFAULT_REDIRECT_URI)
        self.root_folder_id = os.getenv('GOOGLE_DRIVE_ROOT_FOLDER_ID', '')
        self._app_root_id = None

    def is_configured(self):
        return bool(self.client_id and self.client_secret)

    def authorization_url(self, state):
        if not self.is_configured():
            raise RuntimeError('GOOGLE_CLIENT_ID وGOOGLE_CLIENT_SECRET غير معيّنين')
        params = {
            'client_id': self.client_id,
            'redirect_uri': self.redirect_uri,
            'response_type': 'code',
            'scope': ' '.join(DRIVE_SCOPES),
            'access_type': 'offline',
            'prompt': 'consent',
            'state': state,
        }
        from urllib.parse import urlencode
        return f'{GOOGLE_AUTH_URL}?{urlencode(params)}'

    def exchange_code(self, code):
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'code': code,
                'grant_type': 'authorization_code',
                'redirect_uri': self.redirect_uri,
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def refresh_access_token(self, refresh_token):
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'refresh_token': refresh_token,
                'grant_type': 'refresh_token',
            },
            timeout=30,
        )
        self._raise_for_status(resp)
        return resp.json()

    @staticmethod
    def _raise_for_status(resp):
        if resp.ok:
            return
        error_code = ''
        try:
            payload = resp.json()
            error = payload.get('error', {})
            error_code = error.get('status', '') if isinstance(error, dict) else str(error)
        except (ValueError, AttributeError):
            pass
        if resp.status_code in (401, 403) or error_code in ('invalid_grant', 'UNAUTHENTICATED'):
            raise GoogleDriveAuthError('انتهى أو أُلغي تفويض Google Drive؛ أعد ربط الحساب')
        try:
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise GoogleDriveError('تعذّر الاتصال بخدمة Google Drive') from exc

    def save_tokens(self, token_dict):
        token, _ = GoogleDriveToken.objects.get_or_create(pk=1)
        token.set_tokens(token_dict)
        token.save()
        return token

    def get_credentials(self):
        token = GoogleDriveToken.objects.filter(pk=1).first()
        if not token:
            return None
        data = token.get_tokens()
        if not data.get('refresh_token') and not data.get('access_token'):
            return None
        if token.token_expiry and token.token_expiry <= timezone.now() and data.get('refresh_token'):
            try:
                refreshed = self.refresh_access_token(data['refresh_token'])
            except Exception:
                return None
            data.update(refreshed)
            token.set_tokens(data)
            token.save()
        return data

    def is_connected(self):
        credentials = self.get_credentials()
        return bool(credentials and credentials.get('access_token') and credentials.get('refresh_token'))

    def _auth_headers(self):
        creds = self.get_credentials()
        if not creds or not creds.get('access_token'):
            raise GoogleDriveAuthError('Google Drive غير متصل. يجب على المدير ربط الحساب أولاً')
        return {'Authorization': f'Bearer {creds["access_token"]}'}

    def _find_folder(self, name, parent_id):
        escaped_name = str(name).replace('\\', '\\\\').replace("'", "\\'")
        escaped_parent = str(parent_id).replace('\\', '\\\\').replace("'", "\\'")
        q = (
            "mimeType='application/vnd.google-apps.folder' "
            f"and name='{escaped_name}' and '{escaped_parent}' in parents and trashed=false"
        )
        resp = requests.get(
            'https://www.googleapis.com/drive/v3/files',
            headers=self._auth_headers(),
            params={'q': q, 'fields': 'files(id,name)', 'pageSize': '1'},
            timeout=30,
        )
        resp.raise_for_status()
        files = resp.json().get('files', [])
        return files[0]['id'] if files else None

    def _build_folder(self, name, parent_id):
        existing = self._find_folder(name, parent_id)
        if existing:
            return existing
        meta = {'name': name, 'mimeType': 'application/vnd.google-apps.folder', 'parents': [parent_id]}
        resp = requests.post(
            'https://www.googleapis.com/drive/v3/files',
            headers=self._auth_headers(),
            json=meta,
            params={'fields': 'id'},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()['id']

    def ensure_lesson_folder(self, class_name, subject_name, lesson_title):
        return self.ensure_folder_path([
            class_name or 'بدون صف',
            subject_name or 'بدون مادة',
            lesson_title or 'بدون درس',
        ])

    def upload_file(self, filename, data, mimetype, class_name=None, subject_name=None, lesson_title=None):
        parent = self.ensure_lesson_folder(class_name, subject_name, lesson_title)
        metadata = {'name': filename}
        if parent:
            metadata['parents'] = [parent]
        boundary = '----schoolh_drive_boundary'
        head = (
            f'--{boundary}\r\n'
            f'Content-Type: application/json; charset=UTF-8\r\n\r\n'
            f'{json.dumps(metadata)}\r\n'
            f'--{boundary}\r\n'
            f'Content-Type: {mimetype}\r\n\r\n'
        ).encode('utf-8')
        tail = f'\r\n--{boundary}--\r\n'.encode('utf-8')
        payload = head + data + tail
        headers = self._auth_headers()
        headers['Content-Type'] = f'multipart/related; boundary={boundary}'
        resp = requests.post(
            'https://www.googleapis.com/upload/drive/v3/files',
            params={'uploadType': 'multipart', 'fields': 'id,webViewLink,name,mimeType,size'},
            headers=headers,
            data=payload,
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()

    @staticmethod
    def _is_parent_access_error(exc):
        response = getattr(exc, 'response', None)
        return getattr(response, 'status_code', None) in (403, 404)

    def _ensure_app_root(self):
        if not self._app_root_id:
            self._app_root_id = self._build_folder(APP_ROOT_FOLDER_NAME, 'root')
        return self._app_root_id

    def ensure_folder(self, name, parent_id=None):
        if parent_id:
            return self._build_folder(name, parent_id)
        if self.root_folder_id:
            try:
                return self._build_folder(name, self.root_folder_id)
            except requests.HTTPError as exc:
                if not self._is_parent_access_error(exc):
                    raise
        return self._build_folder(name, self._ensure_app_root())

    def ensure_folder_path(self, folder_names):
        """Create or reuse a nested folder path under the configured root."""
        clean_names = [
            ' '.join(str(name or '').split())[:200]
            for name in folder_names
            if ' '.join(str(name or '').split())[:200]
        ]

        def build_from(parent):
            for clean_name in clean_names:
                parent = self._build_folder(clean_name, parent)
            return parent

        if self.root_folder_id:
            try:
                return build_from(self.root_folder_id)
            except requests.HTTPError as exc:
                if not self._is_parent_access_error(exc):
                    raise
        return build_from(self._ensure_app_root())

    def upload_to_folder_id(self, filename, data, mimetype, parent):
        metadata = {'name': filename, 'parents': [parent]}
        boundary = '----schoolh_drive_boundary'
        head = (
            f'--{boundary}\r\n'
            f'Content-Type: application/json; charset=UTF-8\r\n\r\n'
            f'{json.dumps(metadata)}\r\n'
            f'--{boundary}\r\n'
            f'Content-Type: {mimetype}\r\n\r\n'
        ).encode('utf-8')
        tail = f'\r\n--{boundary}--\r\n'.encode('utf-8')
        headers = self._auth_headers()
        headers['Content-Type'] = f'multipart/related; boundary={boundary}'
        resp = requests.post(
            'https://www.googleapis.com/upload/drive/v3/files',
            params={'uploadType': 'multipart', 'fields': 'id,webViewLink,name,mimeType,size'},
            headers=headers,
            data=head + data + tail,
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()

    def upload_to_folder(self, filename, data, mimetype, folder_name):
        parent = self.ensure_folder(folder_name)
        return self.upload_to_folder_id(filename, data, mimetype, parent)

    def upload_to_folder_path(self, filename, data, mimetype, folder_names):
        parent = self.ensure_folder_path(folder_names)
        return self.upload_to_folder_id(filename, data, mimetype, parent)

    def start_resumable_upload(self, filename, mimetype, size, folder_names):
        """Start a Drive upload session so Vercel only receives small chunks."""
        parent = self.ensure_folder_path(folder_names)
        headers = self._auth_headers()
        headers.update({
            'Content-Type': 'application/json; charset=UTF-8',
            'X-Upload-Content-Type': mimetype,
            'X-Upload-Content-Length': str(size),
        })
        resp = requests.post(
            'https://www.googleapis.com/upload/drive/v3/files',
            params={'uploadType': 'resumable', 'fields': 'id,webViewLink,name,mimeType,size'},
            headers=headers,
            json={'name': filename, 'parents': [parent]},
            timeout=30,
        )
        self._raise_for_status(resp)
        session_uri = resp.headers.get('Location', '')
        if not session_uri:
            raise GoogleDriveError('لم تُنشئ Google Drive جلسة رفع صالحة')
        return session_uri

    def upload_resumable_chunk(self, session_uri, data, start, end, total, mimetype):
        headers = self._auth_headers()
        headers.update({
            'Content-Type': mimetype or 'application/octet-stream',
            'Content-Length': str(len(data)),
            'Content-Range': f'bytes {start}-{end}/{total}',
        })
        resp = requests.put(session_uri, headers=headers, data=data, timeout=120)
        if resp.status_code == 308:
            return None
        self._raise_for_status(resp)
        return resp.json()

    def delete_file(self, file_id):
        resp = requests.delete(
            f'https://www.googleapis.com/drive/v3/files/{file_id}',
            headers=self._auth_headers(),
            timeout=30,
        )
        if resp.status_code not in (204, 200, 404):
            resp.raise_for_status()
        return True

    def trash_files(self, file_ids):
        """Move files to the Drive trash (recoverable for 30 days); return how many failed."""
        headers = self._auth_headers()

        def trash(file_id):
            try:
                resp = requests.patch(
                    f'https://www.googleapis.com/drive/v3/files/{file_id}',
                    headers=headers, json={'trashed': True}, timeout=20,
                )
            except requests.RequestException:
                return False
            return resp.status_code in (200, 404)

        with ThreadPoolExecutor(max_workers=8) as pool:
            return sum(not ok for ok in pool.map(trash, file_ids))

    def delete_named_folder(self, name, parent_id=None):
        """Delete a dedicated feature folder and all its contents when it exists."""
        parent = parent_id or self.root_folder_id
        try:
            folder_id = self._find_folder(name, parent) if parent else None
        except requests.HTTPError as exc:
            if parent_id or not self._is_parent_access_error(exc):
                raise
            folder_id = None
        if not folder_id and not parent_id:
            folder_id = self._find_folder(name, self._ensure_app_root())
        if not folder_id:
            return False
        self.delete_file(folder_id)
        return True

    def get_file(self, file_id):
        resp = requests.get(
            f'https://www.googleapis.com/drive/v3/files/{file_id}',
            headers=self._auth_headers(),
            params={'fields': 'id,name,mimeType,size,webViewLink'},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def download_file(self, file_id):
        meta = self.get_file(file_id)
        resp = requests.get(
            f'https://www.googleapis.com/drive/v3/files/{file_id}',
            headers=self._auth_headers(),
            params={'alt': 'media'},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.content, meta.get('mimeType', 'application/octet-stream'), meta.get('name', 'file')
