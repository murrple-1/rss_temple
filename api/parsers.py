from typing import IO, Any, Mapping

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from rest_framework.parsers import BaseParser


class RawBytesParser(BaseParser):
    """Return the request body unparsed, as `bytes`, for any media type.

    Reading the stream skips the `DATA_UPLOAD_MAX_MEMORY_SIZE` check that `request.body` does, so it is done here.
    """

    media_type = "*/*"

    # the stubs allow only mappings as the result, but DRF passes any value through to `request.data`
    def parse(  # type: ignore[override]
        self,
        stream: IO[bytes] | None,
        media_type: str | None = None,
        parser_context: Mapping[str, Any] | None = None,
    ) -> bytes:
        if stream is None:
            return b""

        max_size: int | None = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        if max_size is None:
            return stream.read()

        body = stream.read(max_size + 1)
        if len(body) > max_size:
            raise RequestDataTooBig(
                "Request body exceeded settings.DATA_UPLOAD_MAX_MEMORY_SIZE."
            )
        return body
