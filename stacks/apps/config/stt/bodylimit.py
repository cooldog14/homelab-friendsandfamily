"""ASGI request body cap: reject oversized uploads before multipart buffering."""


class UploadTooLarge(Exception):
    pass


class MaxBodySize:
    """Limit the HTTP request body by Content-Length or streamed byte count."""

    def __init__(self, app, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or ())
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                if int(raw_length) > self.limit:
                    await self._reject(send)
                    return
            except ValueError:
                pass
        received = 0
        rejected = False
        response_started = False

        async def limited_receive():
            nonlocal received, rejected
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    # FastAPI converts form-parse exceptions into HTTP 400, so
                    # send 413 now and hide that later response in send_wrapper.
                    rejected = True
                    await self._reject(send)
                    raise UploadTooLarge
            return message

        async def send_wrapper(message):
            nonlocal response_started
            if rejected:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, send_wrapper)
        except UploadTooLarge:
            if rejected:
                return
            if response_started:
                raise
            rejected = True
            await self._reject(send)

    @staticmethod
    async def _reject(send) -> None:
        body = b'{"detail":"upload too large"}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
