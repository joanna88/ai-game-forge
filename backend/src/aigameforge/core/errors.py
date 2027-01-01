"""Errors that are safe to show to the user."""


class AppError(Exception):
    """An expected application error with a code and a message for the user.

    The message is shown in the web page and in the terminal. Any other exception is treated as
    a bug: the user sees a general message and the details go to the logs.

    Attributes:
        code: Stable error identifier the frontend can rely on.
        message: Message for the user, free of confidential data.
        status: HTTP response code.
    """

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        """Create an error with the given code, message and HTTP status.

        Args:
            code: Stable identifier of the problem.
            message: Explanation for the user.
            status: HTTP response code.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
