"""Simple dev server for the Wordiculum web app."""
import http.server
import os
import webbrowser
from pathlib import Path

PORT = 8080
WEB_DIR = Path(__file__).parent / "web"

os.chdir(WEB_DIR)

class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"  {self.address_string()} {fmt % args}")

print(f"Serving {WEB_DIR}")
print(f"Open:   http://localhost:{PORT}")
print("Ctrl+C to stop\n")
webbrowser.open(f"http://localhost:{PORT}")

with http.server.HTTPServer(("", PORT), Handler) as httpd:
    httpd.serve_forever()
