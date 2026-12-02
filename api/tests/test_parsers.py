import io

from django.core.exceptions import RequestDataTooBig
from django.test import SimpleTestCase, override_settings

from api.parsers import RawBytesParser


class RawBytesParserTestCase(SimpleTestCase):
    def test_no_stream(self):
        self.assertEqual(RawBytesParser().parse(None), b"")

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=10)
    def test_at_limit(self):
        self.assertEqual(
            RawBytesParser().parse(io.BytesIO(b"0123456789")), b"0123456789"
        )

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=10)
    def test_over_limit(self):
        with self.assertRaises(RequestDataTooBig):
            RawBytesParser().parse(io.BytesIO(b"0123456789A"))

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=None)
    def test_no_limit(self):
        body = b"x" * (5 * 1024 * 1024)
        self.assertEqual(RawBytesParser().parse(io.BytesIO(body)), body)
