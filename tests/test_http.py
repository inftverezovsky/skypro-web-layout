"""HTTP acceptance tests; uses only synthetic form data and loopback."""

import contextlib
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import app


class HTTPCase(unittest.TestCase):
    preview = False

    def setUp(self):
        self.server = app.make_server(port=0, preview=self.preview)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())

    def request(self, method, path, body=None, headers=None):
        with contextlib.closing(http.client.HTTPConnection(*self.server.server_address, timeout=3)) as connection:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode('utf-8')


class DefaultHTTPTests(HTTPCase):
    def test_every_get_returns_contacts_html(self):
        for path in ('/', '/contacts.html', '/index.html', '/catalog.html', '/absent/deep/path?q=1', '/404', '/500'):
            with self.subTest(path=path):
                status, headers, body = self.request('GET', path)
                self.assertEqual(status, 200)
                self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
                self.assertIn('<h1', body)
                self.assertIn('Контакты</h1>', body)
                self.assertIn('<html lang="ru">', body)
                self.assertEqual(int(headers['Content-Length']), len(body.encode('utf-8')))

    def test_missing_html_returns_500_without_traceback(self):
        with patch.object(app, 'PAGES', app.PAGES / 'missing-directory'):
            try:
                status, headers, body = self.request('GET', '/')
            except http.client.RemoteDisconnected:
                self.fail('An unavailable HTML file must return an HTML 500 response')
        self.assertEqual(status, 500)
        self.assertTrue(headers['Content-Type'].startswith('text/html'))
        self.assertNotIn(str(app.PAGES), body)
        self.assertNotIn('Traceback', body)


class PostHTTPTests(HTTPCase):
    def test_post_prints_all_fields_and_returns_html(self):
        fields = [('name', 'Тестовый пользователь'), ('email', 'user@example.com'), ('message', '<script>alert(1)</script>\nПроверка + &'), ('extra', ''), ('tag', 'один'), ('tag', 'два')]
        body = urlencode(fields).encode('utf-8')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status, headers, response = self.request('POST', '/any/path', body, {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'})
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
        self.assertIn('Сообщение принято', response)
        self.assertNotIn('<script>alert(1)</script>', response)
        logged = json.loads(output.getvalue())
        self.assertEqual(logged, {'name': ['Тестовый пользователь'], 'email': ['user@example.com'], 'message': ['<script>alert(1)</script>\nПроверка + &'], 'extra': [''], 'tag': ['один', 'два']})

    def test_invalid_form_requests_are_rejected_without_logging(self):
        valid = {'name': 'Тест', 'email': 'user@example.com', 'message': 'Сообщение'}
        cases = [
            ('missing-name', {'email': valid['email'], 'message': valid['message']}, 400),
            ('blank-name', {**valid, 'name': '   '}, 400),
            ('invalid-email', {**valid, 'email': 'invalid'}, 400),
            ('blank-message', {**valid, 'message': ''}, 400),
            ('long-name', {**valid, 'name': 'a' * 101}, 400),
            ('long-message', {**valid, 'message': 'a' * 4001}, 400),
        ]
        for name, fields, expected in cases:
            with self.subTest(case=name):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    status, headers, body = self.request('POST', '/contacts.html', urlencode(fields), {'Content-Type': 'application/x-www-form-urlencoded'})
                self.assertEqual(status, expected)
                self.assertTrue(headers['Content-Type'].startswith('text/html'))
                self.assertEqual(output.getvalue(), '')

    def test_invalid_transport_inputs_are_rejected(self):
        cases = [
            ('wrong-media', b'{}', {'Content-Type': 'application/json'}, 415),
            ('negative-length', b'', {'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': '-1'}, 400),
            ('invalid-length', b'', {'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': 'oops'}, 400),
            ('huge-length', b'', {'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': '9' * 5000}, 413),
            ('too-large', b'x' * 16385, {'Content-Type': 'application/x-www-form-urlencoded'}, 413),
            ('invalid-utf8', b'name=%FF', {'Content-Type': 'application/x-www-form-urlencoded'}, 400),
            ('invalid-percent', b'name=%GG', {'Content-Type': 'application/x-www-form-urlencoded'}, 400),
            ('too-many-fields', '&'.join(f'x{i}=x' for i in range(51)).encode(), {'Content-Type': 'application/x-www-form-urlencoded'}, 400),
            ('chunked', b'0\r\n\r\n', {'Content-Type': 'application/x-www-form-urlencoded', 'Transfer-Encoding': 'chunked'}, 400),
        ]
        for name, request_body, headers, expected in cases:
            with self.subTest(case=name):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    try:
                        status, response_headers, _ = self.request('POST', '/', request_body, headers)
                    except (http.client.RemoteDisconnected, TimeoutError):
                        self.fail('Malformed requests must receive a defined HTML response, not disconnect')
                self.assertEqual(status, expected)
                self.assertTrue(response_headers['Content-Type'].startswith('text/html'))
                self.assertEqual(output.getvalue(), '')

    def test_missing_content_length_is_411(self):
        with contextlib.closing(http.client.HTTPConnection(*self.server.server_address, timeout=3)) as connection:
            connection.putrequest('POST', '/')
            connection.putheader('Content-Type', 'application/x-www-form-urlencoded')
            connection.endheaders()
            try:
                response = connection.getresponse()
            except (http.client.RemoteDisconnected, TimeoutError):
                self.fail('Missing Content-Length must receive 411')
            self.assertEqual(response.status, 411)
            self.assertTrue(response.getheader('Content-Type').startswith('text/html'))
            response.read()


class PreviewHTTPTests(HTTPCase):
    preview = True

    def test_preview_serves_four_documents(self):
        for path, title in (('/', 'Главная'), ('/index.html', 'Главная'), ('/catalog.html', 'Каталог'), ('/category.html', 'Категория 1'), ('/contacts.html?from=card', 'Контакты')):
            with self.subTest(path=path):
                status, headers, body = self.request('GET', path)
                self.assertEqual(status, 200)
                self.assertIn(f'{title}</h1>', body)
                self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')

    def test_preview_unknown_and_traversal_are_html_404(self):
        for path in ('/missing', '/app.py', '/../../app.py', '/%2e%2e/app.py'):
            with self.subTest(path=path):
                status, headers, body = self.request('GET', path)
                self.assertEqual(status, 404)
                self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
                self.assertIn('Страница не найдена', body)
                self.assertNotIn('class ContactHandler', body)


if __name__ == '__main__':
    unittest.main()
