"""Exercise the real CLI with an ephemeral loopback port and owned PID."""

import contextlib
import http.client
import json
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import unittest
from urllib.parse import urlsplit


class CLITests(unittest.TestCase):
    def test_cli_starts_from_another_cwd_and_stops_cleanly(self):
        root = Path(__file__).resolve().parents[1]
        for preview, title in ((False, 'Контакты'), (True, 'Главная')):
            with self.subTest(preview=preview):
                command = [getattr(sys, '_base_executable', sys.executable), '-B', '-u', str(root / 'app.py'), '--port', '0']
                if preview:
                    command.append('--preview')
                flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == 'win32' else 0
                process = subprocess.Popen(command, cwd=root / 'tests', stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True, encoding='utf-8', creationflags=flags)
                lines = queue.Queue()
                reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
                reader.start()
                try:
                    line = lines.get(timeout=8)
                    self.assertTrue(line, 'CLI must start a working HTTP server and report its URL')
                    started = json.loads(line)
                    url = urlsplit(started['url'])
                    self.assertEqual(url.hostname, '127.0.0.1')
                    self.assertEqual(started['pid'], process.pid)
                    self.assertEqual(started['mode'], 'preview' if preview else 'contacts')
                    with contextlib.closing(http.client.HTTPConnection(url.hostname, url.port, timeout=3)) as connection:
                        connection.request('GET', '/')
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertIn(f'{title}</h1>', response.read().decode('utf-8'))
                    process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == 'win32' else signal.SIGINT)
                    out, err = process.communicate(timeout=8)
                    self.assertEqual(process.returncode, 0, err)
                    self.assertIn('Server stopped', out)
                    self.assertNotIn('Traceback', err)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    reader.join(timeout=2)
                    process.stdout.close()
                    process.stderr.close()


if __name__ == '__main__':
    unittest.main()
