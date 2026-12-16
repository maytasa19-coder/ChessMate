"""Domain exceptions shared by all modules."""
class ChessRobotError(Exception):
    """Base error for ChessMate."""

class ConfigError(ChessRobotError): pass
class CalibrationError(ChessRobotError): pass
class VisionError(ChessRobotError): pass
class AlignmentErrorFailed(ChessRobotError): pass
class IllegalMoveError(ChessRobotError): pass
class UnreachableError(ChessRobotError): pass
class NavigationError(ChessRobotError): pass
class HardwareError(ChessRobotError): pass
