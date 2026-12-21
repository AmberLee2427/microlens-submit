"""Run the existing gdrive CLI over IPv4 for this process only.

On this Mac, Python's default Google connections took over 30 seconds while
IPv4 completed in 0.11 seconds. This leaves the CLI and credentials unchanged.
"""

import socket

_getaddrinfo = socket.getaddrinfo


def ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if family in (socket.AF_UNSPEC, socket.AF_INET):
        family = socket.AF_INET
    return _getaddrinfo(host, port, family, type, proto, flags)


socket.getaddrinfo = ipv4_getaddrinfo

if __name__ == "__main__":
    from gdrive.cli import main

    raise SystemExit(main())
