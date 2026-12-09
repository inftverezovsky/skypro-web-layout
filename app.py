"""Local HTTP exercise."""

import argparse
import json
import os
import re
import signal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PAGES = Path(__file__).resolve().parent / 'pages'
PREVIEW_ROUTES = {
    '/': 'index.html',
    '/index.html': 'index.html',
    '/catalog.html': 'catalog.html',
    '/category.html': 'category.html',
    '/contacts.html': 'contacts.html',
}


class ContactHandler(BaseHTTPRequestHandler):
    preview = False

    def send_page(self, filename, status=200):
        try:
            with open(PAGES / filename, encoding='utf-8') as file:
                body = file.read().encode('utf-8')
        except (OSError, UnicodeError):
            self.send_error(500, explain='Страница временно недоступна.')
            return
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get('Transfer-Encoding'):
            self.send_error(400, explain='Chunked-запросы не поддерживаются.')
            return
        lengths = self.headers.get_all('Content-Length', [])
        if not lengths:
            self.send_error(411, explain='Нужен заголовок Content-Length.')
            return
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
            self.send_error(400, explain='Некорректная длина запроса.')
            return
        if len(lengths[0]) > 5:
            self.send_error(413, explain='Размер формы не должен превышать 16 КиБ.')
            return
        length = int(lengths[0])
        if length > 16384:
            self.send_error(413, explain='Размер формы не должен превышать 16 КиБ.')
            return
        if (self.headers.get_content_type() != 'application/x-www-form-urlencoded'
                or self.headers.get_content_charset('utf-8').lower() != 'utf-8'):
            self.send_error(415, explain='Нужна форма application/x-www-form-urlencoded в UTF-8.')
            return
        self.connection.settimeout(3)
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('Incomplete body')
            body = raw.decode('utf-8')
            if re.search(r'%(?![0-9a-fA-F]{2})', body):
                raise ValueError('Invalid percent encoding')
            fields = parse_qs(body, keep_blank_values=True, encoding='utf-8',
                              errors='strict', max_num_fields=50)
        except (ValueError, TimeoutError):
            self.send_error(400, explain='Некорректные данные формы.')
            return
        limits = {'name': 100, 'email': 254, 'message': 4000}
        if any(len(fields.get(key, [])) != 1 or not fields[key][0].strip()
               or len(fields[key][0]) > limit for key, limit in limits.items()):
            self.send_error(400, explain='Проверьте обязательные поля и длину значений.')
            return
        if not re.fullmatch(r'[^\s@]+@[^\s@]+', fields['email'][0]):
            self.send_error(400, explain='Проверьте адрес электронной почты.')
            return
        # JSON escapes control characters and remains printable in any console.
        print(json.dumps(fields, ensure_ascii=True), flush=True)
        self.send_page('received.html')

    def do_GET(self):
        if not self.preview:
            self.send_page('contacts.html')
            return
        filename = PREVIEW_ROUTES.get(urlsplit(self.path).path)
        self.send_page(filename or '404.html', 200 if filename else 404)


def make_server(port=0, preview=False):
    handler = type('ConfiguredContactHandler', (ContactHandler,), {'preview': preview})
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


def stop_on_signal(signum, frame):
    """Turn an owned process stop signal into normal server cleanup."""
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description='Учебный HTTP-сервер: только 127.0.0.1.')
    parser.add_argument('--port', type=int, default=0, help='0: выбрать свободный порт автоматически')
    parser.add_argument('--preview', action='store_true', help='Показать все макеты и страницу 404')
    args = parser.parse_args()
    signal.signal(signal.SIGINT, stop_on_signal)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, stop_on_signal)
    with make_server(port=args.port, preview=args.preview) as server:
        print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}',
                          'mode': 'preview' if args.preview else 'contacts',
                          'pid': os.getpid()}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    print('Server stopped', flush=True)


if __name__ == '__main__':
    main()
