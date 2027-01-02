"""nginx/files/speed.conf with a real nginx. Run: python3 -m unittest discover -s nginx/tests"""

import http.client
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

CONF = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "files", "speed.conf"
)
NGINX = shutil.which("nginx") or (
    "/usr/sbin/nginx" if os.path.exists("/usr/sbin/nginx") else None
)


@unittest.skipUnless(NGINX, "nginx not installed")
class SpeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        os.chmod(cls.tmp, 0o755)
        root = os.path.join(cls.tmp, "www")
        os.makedirs(os.path.join(root, ".git"))
        for name, text in {
            "index.html": "<html><body>test</body></html>",
            "downloading": "x" * 100000,
            "upload": "",
            ".git/config": "secret",
        }.items():
            with open(os.path.join(root, name), "w") as f:
                f.write(text)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        with open(CONF) as f:
            conf = f.read()
        conf = conf.replace("127.0.0.1:8378", "127.0.0.1:%d" % cls.port)
        conf = conf.replace("/srv/www/speed.ffmuc.net", root)
        temp = "".join(
            "%s_temp_path %s/%s;\n" % (n, cls.tmp, n)
            for n in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
        )
        path = os.path.join(cls.tmp, "nginx.conf")
        with open(path, "w") as f:
            f.write(
                "daemon off; master_process off; pid %s/pid;\nevents {}\n"
                "http { types { text/html html; }\n%s%s}\n" % (cls.tmp, temp, conf)
            )
        cls.proc = subprocess.Popen(
            [NGINX, "-e", os.path.join(cls.tmp, "error.log"), "-c", path]
        )
        cls.addClassCleanup(cls.proc.wait, 5)
        cls.addClassCleanup(cls.proc.terminate)
        deadline = time.monotonic() + 5
        while True:
            try:
                socket.create_connection(("127.0.0.1", cls.port), 0.1).close()
                return
            except OSError:
                if time.monotonic() > deadline or cls.proc.poll() is not None:
                    raise
                time.sleep(0.05)

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request(method, path, body)
        response = conn.getresponse()
        return response, response.read()

    def test_page(self):
        response, body = self.request("GET", "/")
        self.assertEqual(
            (response.status, body), (200, b"<html><body>test</body></html>")
        )

    def test_download_is_unchanged(self):
        response, body = self.request("GET", "/downloading?n=0.1")
        self.assertEqual((response.status, len(body)), (200, 100000))
        self.assertIsNone(response.getheader("Content-Encoding"))

    def test_upload_is_accepted_and_dropped(self):
        response, body = self.request("POST", "/upload?n=0.1", b"x" * 31457280)
        self.assertEqual((response.status, body), (200, b""))
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), "*")

    def test_preflight(self):
        response = self.request("OPTIONS", "/upload")[0]
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), "*")
        self.assertIn("POST", response.getheader("Access-Control-Allow-Methods"))

    def test_git_directory_is_hidden(self):
        self.assertEqual(self.request("GET", "/.git/config")[0].status, 404)


if __name__ == "__main__":
    unittest.main()
