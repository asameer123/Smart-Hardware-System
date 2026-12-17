class ServiceError(Exception):
    """Business-rule failure raised by the service layer.

    Carries a machine-readable code and a safe, human-readable message that
    the API exception handler renders in the standard error envelope.
    """

    def __init__(self, code, message, status_code=400, fields=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.fields = fields
