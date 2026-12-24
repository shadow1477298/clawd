from http.server import ThreadingHTTPServer
from socketserver import TCPServer


class Server(ThreadingHTTPServer):
    """For the helpers, on 127.0.0.1 only. Python's own looks up this computer's name on the network, and macOS then asks to allow that."""
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
