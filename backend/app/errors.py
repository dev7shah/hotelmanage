class AppError(Exception):
    """Domain error mapped cleanly to HTTP status codes and structured JSON envelopes."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        self.status_code = status_code
        self.code = code
        self.detail = detail
        super().__init__(detail)


class NotFoundError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(status_code=404, code=code, detail=detail)


class ConflictError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(status_code=409, code=code, detail=detail)
