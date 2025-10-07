"""Zaber linear stage controller abstractions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

try:
    from zaber_motion import Library, Units
    from zaber_motion.ascii import Connection
except Exception:  # pragma: no cover - optional dependency for simulation
    Library = None
    Units = None
    Connection = None


class ZaberControllerError(Exception):
    """Raised when the controller cannot communicate with the Zaber stage."""


@dataclass
class ZaberConfiguration:
    """Configuration options for connecting to a Zaber stage."""

    port: str
    baud_rate: int = 115200
    device_index: int = 0
    axis_index: int = 1


class BaseZaberController:
    """Interface implemented by Zaber controller backends."""

    def move_absolute(self, position_mm: float) -> None:
        raise NotImplementedError

    def get_position(self) -> float:
        raise NotImplementedError

    def home(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


class RealZaberController(BaseZaberController):
    """Concrete implementation that uses :mod:`zaber_motion`."""

    def __init__(self, config: ZaberConfiguration) -> None:
        if Connection is None or Units is None:
            raise ZaberControllerError(
                "The zaber-motion Python package is not available. Install it to communicate "
                "with real hardware."
            )
        Library.enable_device_db_store()  # Ensures the device database is loaded on Windows
        try:
            self._connection = Connection.open_serial_port(config.port, baud_rate=config.baud_rate)
        except Exception as exc:  # pragma: no cover - requires hardware
            raise ZaberControllerError(f"Unable to open Zaber serial port {config.port}: {exc}") from exc

        try:
            devices = self._connection.detect_devices()
            if not devices:
                raise ZaberControllerError("No Zaber devices detected on the connection.")
            device_index = min(config.device_index, len(devices) - 1)
            self._device = devices[device_index]
            self._axis = self._device.get_axis(config.axis_index)
        except Exception as exc:  # pragma: no cover - requires hardware
            self._connection.close()
            raise ZaberControllerError(f"Failed to initialize Zaber device: {exc}") from exc

    def move_absolute(self, position_mm: float) -> None:
        from zaber_motion import Units as _Units

        self._axis.move_absolute(position_mm, _Units.LENGTH_MILLIMETRES)

    def get_position(self) -> float:
        from zaber_motion import Units as _Units

        return float(self._axis.get_position(_Units.LENGTH_MILLIMETRES))

    def home(self) -> None:
        self._axis.home()

    def close(self) -> None:
        self._connection.close()


class SimulatedZaberController(BaseZaberController):
    """Fallback implementation used when hardware is unavailable."""

    def __init__(self, initial_position_mm: float = 0.0) -> None:
        self._position = float(initial_position_mm)

    def move_absolute(self, position_mm: float) -> None:
        self._position = float(position_mm)

    def get_position(self) -> float:
        return self._position

    def home(self) -> None:
        self._position = 0.0

    def close(self) -> None:
        pass


def create_zaber_controller(config: Optional[ZaberConfiguration], simulate: bool = False) -> BaseZaberController:
    """Create a Zaber controller instance.

    Parameters
    ----------
    config:
        Serial configuration used for hardware mode. Required when ``simulate`` is ``False``.
    simulate:
        When ``True`` the function always returns :class:`SimulatedZaberController`.

    Returns
    -------
    BaseZaberController
        The instantiated controller implementation.
    """

    if simulate:
        return SimulatedZaberController()

    if config is None:
        raise ZaberControllerError("A configuration is required to initialize the Zaber controller.")

    return RealZaberController(config)
