"""The errors ucli raises: one class per way a caller handles them.

Every message is safe to show a user: it never holds an API key, a request
body, or any part of a response but the API's own error code and message.
"""

from collections.abc import Iterable


class UcliError(Exception):
    """Anything ucli refuses or fails at, with a short ``snake_case`` code."""

    code = "ucli_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class TransportError(UcliError):
    """The console could not be reached, or stopped answering.

    ``sent`` says whether the request may have reached the console: after a
    change was sent, its outcome is unknown.
    """

    code = "connection_failed"

    def __init__(self, message: str, *, sent: bool, code: str | None = None) -> None:
        super().__init__(message, code=code)
        self.sent = sent


class ApiError(UcliError):
    """The console answered a request with an error.

    ``api_code`` and ``api_message`` are the API's own, such as
    ``api.request.invalid-filter``, when its body had them.
    """

    code = "request_refused"

    def __init__(  # noqa: PLR0913 - one keyword per part of the API's error.
        self,
        message: str,
        *,
        status: int,
        api_code: str | None = None,
        api_message: str | None = None,
        request_id: str | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message, code=code)
        self.status = status
        self.api_code = api_code
        self.api_message = api_message
        self.request_id = request_id


class AuthenticationError(ApiError):
    """The console refused the API key: missing, wrong, or revoked."""

    code = "authentication_failed"


class NotFoundError(UcliError):
    """No resource has the given ID or name."""

    code = "not_found"


class ConfigurationError(UcliError):
    """A profile, the configuration file, the credentials, or the ``UCLI_*``
    environment variables that stand in for a profile, are missing, wrong, or
    unsafe to use."""

    code = "invalid_configuration"


class InputError(UcliError):
    """What a person gave a front end cannot be used: a file, an option's
    value, or an answer; or a change nobody was there to confirm."""

    code = "invalid_input"


class ResponseError(UcliError):
    """The console answered with something ucli cannot read."""

    code = "invalid_response"


class FilterError(UcliError):
    """A filter that cannot be parsed, or that the resource does not allow.

    ``position`` is the offset into the parsed text where it went wrong.
    """

    code = "invalid_filter"

    def __init__(self, message: str, *, position: int | None = None) -> None:
        super().__init__(message)
        self.position = position


class AmbiguousNameError(UcliError):
    """A name matched more than one resource; ``ids`` are theirs."""

    code = "ambiguous_name"

    def __init__(self, message: str, *, ids: Iterable[str]) -> None:
        super().__init__(message)
        self.ids = tuple(ids)


class UnwritableError(UcliError):
    """A resource an update cannot write back as it was read: it holds fields
    ucli does not model, which the update would drop (code
    ``unknown_fields``), or values the API refuses in a write (code
    ``unwritable_values``), and ``fields`` names them; or the console lets
    nobody change it (code ``not_configurable``)."""

    code = "unknown_fields"

    def __init__(
        self, message: str, *, fields: Iterable[str], code: str | None = None
    ) -> None:
        super().__init__(message, code=code)
        self.fields = tuple(fields)
