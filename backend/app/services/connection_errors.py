from fastapi import HTTPException


class CredentialRejected(HTTPException):
    def __init__(self):
        super().__init__(403, "The provider rejected the credential. Reconnect with a current token.")
