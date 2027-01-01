"""python serve.py [port] : this folder on http://127.0.0.1:8790/ (this computer only; Windows, macOS and Linux)

The page can keep a result in results/ (PUT /results/NAME). Another site cannot: it would need a header that a browser does not let it send here.
"""
import functools, http.server, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


class Page(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript'}

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')            # these two: memory that several workers share, for the router
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        super().end_headers()

    def do_PUT(self):
        m, n = re.fullmatch(r'/results/([A-Za-z0-9_-]{1,60}\.(?:cst|place))', self.path), int(self.headers.get('Content-Length') or 0)
        host = self.headers.get('Host', '').split(':')[0] in ('127.0.0.1', 'localhost')
        if not m or not host or self.headers.get('X-Gpu-Place') != '1' or not 0 < n < 64 << 20:
            self.send_error(403)
            return
        os.makedirs(HERE + '/results', exist_ok=True)
        try:
            with open(HERE + '/results/' + m[1], 'xb') as f:      # (never over a file that is there)
                f.write(self.rfile.read(n))
        except FileExistsError:
            self.send_error(409)
            return
        self.send_response(201)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    print('http://127.0.0.1:%d/' % port, flush=True)
    http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(Page, directory=HERE)).serve_forever()
