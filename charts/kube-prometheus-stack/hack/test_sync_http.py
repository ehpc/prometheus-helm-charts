import contextlib
import http.server
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest


DASHBOARD = b'items:\n  - data:\n      demo.json: \"{\\\"templating\\\": {\\\"list\\\": []}}\"\n'
RULES = b'spec:\n  groups:\n    - name: example\n      rules:\n        - alert: TestAlert\n          expr: up\n          for: 1m\n          labels:\n            severity: warning\n          annotations:\n            summary: example\n'


class FixtureHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        content = DASHBOARD if self.path == '/dashboard' else RULES
        self.send_response(200)
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_args):
        pass


def load_copy(source, destination):
    shutil.copy(source, destination)
    spec = importlib.util.spec_from_file_location(destination.stem, destination)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MaintenanceHTTPTest(unittest.TestCase):
    def test_http_sources_generate_dashboard_and_rules(self):
        server = http.server.HTTPServer(('127.0.0.1', 0), FixtureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        original_cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                chart = Path(tmp) / 'chart'
                hack = chart / 'hack'
                hack.mkdir(parents=True)
                (chart / 'templates' / 'prometheus').mkdir(parents=True)
                output = chart / 'output'
                source_dir = Path(__file__).resolve().parent
                dashboard = load_copy(source_dir / 'sync_grafana_dashboards.py', hack / 'sync_grafana_dashboards.py')
                rules = load_copy(source_dir / 'sync_prometheus_rules.py', hack / 'sync_prometheus_rules.py')
                base = 'http://127.0.0.1:%d' % server.server_port
                dashboard.charts = [{
                    'source': base + '/dashboard', 'destination': str(output),
                    'type': 'yaml', 'min_kubernetes': '1.14.0-0',
                    'multicluster_key': '.Values.test',
                }]
                dashboard.main()
                self.assertIn('demo.json', (output / 'demo.yaml').read_text())
                rules.charts = [{
                    'source': base + '/rules', 'destination': str(output),
                    'min_kubernetes': '1.14.0-0',
                }]
                rules.main()
                self.assertIn('alert: TestAlert', (output / 'example.yaml').read_text())
        finally:
            os.chdir(original_cwd)
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
