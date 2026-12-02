import ipaddress
import socket
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from requests.exceptions import RequestException

from api import rss_requests
from api.tests import TestFileServerTestCase


class IsPublicIpTestCase(SimpleTestCase):
    def test_blocks_non_public(self):
        for addr in (
            "127.0.0.1",
            "10.0.0.1",
            "192.168.1.1",
            "172.16.0.1",
            "169.254.169.254",  # link-local / cloud metadata
            "0.0.0.0",
            "::1",
            "fe80::1",
            "::ffff:127.0.0.1",  # IPv4-mapped loopback
        ):
            with self.subTest(addr=addr):
                self.assertFalse(rss_requests._is_public_ip(ipaddress.ip_address(addr)))

    def test_allows_public(self):
        for addr in ("8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"):
            with self.subTest(addr=addr):
                self.assertTrue(rss_requests._is_public_ip(ipaddress.ip_address(addr)))

    def test_validate_url_rejects_non_http_scheme(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "gopher://x/"):
            with self.subTest(url=url):
                with self.assertRaises(RequestException):
                    rss_requests._validate_url_is_public(url)

    def test_validate_url_accepts_bytes(self):
        with patch.object(
            socket, "getaddrinfo", return_value=_addrinfos("93.184.215.14")
        ):
            rss_requests._validate_url_is_public(b"https://example.com/rss.xml")

        with patch.object(socket, "getaddrinfo", return_value=_addrinfos("127.0.0.1")):
            with self.assertRaises(RequestException):
                rss_requests._validate_url_is_public(b"https://example.com/rss.xml")

    def test_validate_url_rejects_missing_host(self):
        for url in ("http:///rss.xml", "https://"):
            with self.subTest(url=url):
                with self.assertRaisesRegex(RequestException, "no host"):
                    rss_requests._validate_url_is_public(url)

    def test_validate_url_rejects_unresolvable_host(self):
        with patch.object(socket, "getaddrinfo", side_effect=socket.gaierror):
            with self.assertRaisesRegex(RequestException, "unable to resolve"):
                rss_requests._validate_url_is_public("https://doesnotexist.invalid/")

    def test_validate_url_rejects_any_private_record(self):
        # a host with one public and one private record must still be rejected:
        # the connection could go to either
        for ips in (
            ("93.184.215.14", "10.0.0.1"),
            ("10.0.0.1", "93.184.215.14"),
            ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", "::1"),
        ):
            with self.subTest(ips=ips):
                with patch.object(socket, "getaddrinfo", return_value=_addrinfos(*ips)):
                    with self.assertRaisesRegex(RequestException, "non-public"):
                        rss_requests._validate_url_is_public("https://example.com/")

    def test_validate_url_allows_all_public_records(self):
        with patch.object(
            socket,
            "getaddrinfo",
            return_value=_addrinfos(
                "93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"
            ),
        ) as getaddrinfo:
            rss_requests._validate_url_is_public("https://example.com:8443/rss.xml")

        getaddrinfo.assert_called_once_with(
            "example.com", 8443, proto=socket.IPPROTO_TCP
        )


def _addrinfos(*ips: str):
    return [
        (
            socket.AF_INET6 if ":" in ip else socket.AF_INET,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            (ip, 443),
        )
        for ip in ips
    ]


class _FakeBaseConnection:
    def __init__(self, sock: Mock):
        self.sock = sock

    def _new_conn(self):
        return self.sock


class _FakeValidatingConnection(rss_requests._PeerValidationMixin, _FakeBaseConnection):
    pass


class PeerValidationTestCase(SimpleTestCase):
    def test_allows_public_peer(self):
        sock = Mock()
        sock.getpeername.return_value = ("93.184.215.14", 443)

        self.assertIs(_FakeValidatingConnection(sock)._new_conn(), sock)
        sock.close.assert_not_called()

    def test_rejects_and_closes_private_peer(self):
        for peer in (("10.0.0.1", 443), ("::ffff:169.254.169.254", 443, 0, 0)):
            with self.subTest(peer=peer):
                sock = Mock()
                sock.getpeername.return_value = peer

                with self.assertRaisesRegex(RequestException, "non-public"):
                    _FakeValidatingConnection(sock)._new_conn()

                sock.close.assert_called_once()

    def test_rejects_and_closes_unknown_peer(self):
        for side_effect in (OSError("not connected"), None):
            with self.subTest(side_effect=side_effect):
                sock = Mock()
                if side_effect is not None:
                    sock.getpeername.side_effect = side_effect
                else:
                    # e.g. an AF_UNIX socket, whose peer name is a path
                    sock.getpeername.return_value = ("/tmp/socket",)

                with self.assertRaisesRegex(RequestException, "peer address"):
                    _FakeValidatingConnection(sock)._new_conn()

                sock.close.assert_called_once()

    def test_ssrf_safe_session_validates_both_schemes(self):
        session = rss_requests._get_ssrf_safe_session()
        self.assertIs(rss_requests._get_ssrf_safe_session(), session)

        for url in ("http://example.com/", "https://example.com/"):
            with self.subTest(url=url):
                adapter = session.get_adapter(url)
                self.assertIsInstance(adapter, rss_requests._SSRFValidatingAdapter)
                pool = adapter.poolmanager.connection_from_url(url)
                self.assertTrue(
                    issubclass(pool.ConnectionCls, rss_requests._PeerValidationMixin)
                )


@override_settings(RSS_REQUESTS_BLOCK_PRIVATE_ADDRESSES=True)
class BlockingEnabledTestCase(TestFileServerTestCase):
    def test_preflight_blocks_loopback(self):
        # the live server binds to loopback, which the pre-flight DNS check
        # rejects before any connection is made
        with self.assertRaises(RequestException):
            rss_requests.get(f"{self.live_server_url}/")

    def test_connect_time_blocks_loopback(self):
        # bypass the pre-flight lookup to prove the connect-time peer check (the
        # DNS-rebinding guard) independently blocks a loopback peer: the socket
        # connects successfully, then is rejected on its real address
        with patch.object(rss_requests, "_validate_url_is_public", lambda url: None):
            with self.assertRaises(RequestException) as cm:
                rss_requests.get(f"{self.live_server_url}/")

        self.assertIn("non-public", str(cm.exception))
