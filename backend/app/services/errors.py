"""One error type for business-rule failures. Routers turn it into an HTTP response (see main.py);
the assistant's tools turn it into a plain sentence the LLM can relay to the customer."""


class ServiceError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
