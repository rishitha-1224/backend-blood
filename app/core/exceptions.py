from fastapi import HTTPException, status


class CreditialsException(HTTPException):
    def __init__(self, detail: str = "Could not validate credentials"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        )


class PermissionDeniedException(HTTPException):
    def __init__(self, detail: str = "Permission denied"):
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


class RecordNotFoundException(HTTPException):
    def __init__(self, detail: str = "Record not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


class RecordAlreadyExistsException(HTTPException):
    def __init__(self, detail: str = "Record already exists"):
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)


class InvalidStatusTransitionException(HTTPException):
    def __init__(self, detail: str = "Invalid state transition in workflow"):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class InsufficientInventoryException(HTTPException):
    def __init__(self, detail: str = "Unavailable or insufficient compatible units in inventory"):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
