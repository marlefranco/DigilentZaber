"""Digilent Discovery 3 interface definitions."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

try:
    from pydwf import (
        AnalogIn,
        DigitalIn,
        DwfAcquisitionMode,
        DwfDigitalInSampleMode,
        DwfState,
        PyDwfError,
        DwfLibrary,
    )
except Exception:  # pragma: no cover - optional dependency for simulation
    AnalogIn = None
    DigitalIn = None
    DwfAcquisitionMode = None
    DwfDigitalInSampleMode = None
    DwfState = None
    PyDwfError = None
    DwfLibrary = None


class DigilentInterfaceError(Exception):
    """Raised when the Digilent Discovery cannot be accessed."""


@dataclass
class DigilentConfiguration:
    """Configuration parameters for the Digilent interface."""

    device_index: int = 0
    sample_rate: float = 10_000.0
    digital_high_level: float = 3.3


class BaseDigilentInterface:
    """Interface implemented by concrete Digilent backends."""

    sample_rate: float

    def configure(self, sample_rate: Optional[float] = None) -> None:
        raise NotImplementedError

    def acquire(self, duration_seconds: float) -> Sequence[Tuple[float, float, float]]:
        """Collect samples for the requested duration."""
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


class RealDigilentInterface(BaseDigilentInterface):
    """Implementation backed by the WaveForms SDK."""

    def __init__(self, config: DigilentConfiguration) -> None:
        if DwfLibrary is None:
            raise DigilentInterfaceError(
                "The pydwf package and Digilent WaveForms SDK must be installed to access the Discovery 3."
            )

        try:
            self._library = DwfLibrary()
        except PyDwfError as exc:  # pragma: no cover - requires SDK
            raise DigilentInterfaceError("Unable to load the Digilent WaveForms library.") from exc

        devices = self._library.enumerate_devices()
        if not devices:
            raise DigilentInterfaceError("No Digilent devices detected. Connect a Discovery 3 and try again.")

        if config.device_index >= len(devices):
            raise DigilentInterfaceError(
                f"Requested device index {config.device_index} but only {len(devices)} device(s) are available."
            )

        self._device = self._library.device_open(config.device_index)
        self._analog_in = AnalogIn(self._device)
        self._digital_in = DigitalIn(self._device)
        self._digital_high_level = float(config.digital_high_level)
        self.sample_rate = float(config.sample_rate)

        self.configure(self.sample_rate)

    def configure(self, sample_rate: Optional[float] = None) -> None:
        if sample_rate is not None:
            self.sample_rate = float(sample_rate)

        buffer_size = min(8192, self._analog_in.bufferSizeInfo()[1])
        self._analog_in.reset()
        self._analog_in.frequencySet(self.sample_rate)
        self._analog_in.channelEnableSet(0, True)
        self._analog_in.channelRangeSet(0, 5.0)
        self._analog_in.acquisitionModeSet(DwfAcquisitionMode.Record)
        self._analog_in.bufferSizeSet(buffer_size)

        self._digital_in.reset()
        internal_clock = self._digital_in.internalClockInfo()
        divider = max(1, int(round(internal_clock / self.sample_rate)))
        self.sample_rate = internal_clock / divider
        self._digital_in.dividerSet(divider)
        self._digital_in.sampleFormatSet(16)
        self._digital_in.sampleModeSet(DwfDigitalInSampleMode.Simple)

    def acquire(self, duration_seconds: float) -> Sequence[Tuple[float, float, float]]:
        duration_seconds = max(duration_seconds, 0.0)
        if duration_seconds == 0:
            return []

        expected_samples = int(math.ceil(duration_seconds * self.sample_rate))
        analog_data: List[float] = []
        digital_data: List[int] = []

        self._analog_in.recordLengthSet(duration_seconds)
        self._analog_in.configure(True, True)
        self._digital_in.configure(True, True)

        try:
            while True:
                analog_state = self._analog_in.status(True)
                if analog_state == DwfState.Done and len(analog_data) >= expected_samples:
                    break

                available = self._analog_in.statusSamplesValid()
                if available:
                    analog_chunk = self._analog_in.statusData(0, available)
                    analog_data.extend(float(value) for value in analog_chunk)

                digital_available = self._digital_in.statusSamplesValid()
                if digital_available:
                    digital_chunk = self._digital_in.statusData(digital_available)
                    digital_data.extend(int(value) for value in digital_chunk)

                if analog_state == DwfState.Done and self._digital_in.status(True) == DwfState.Done:
                    break

                time.sleep(0.005)
        finally:
            self._analog_in.configure(False, False)
            self._digital_in.configure(False, False)

        sample_count = min(len(analog_data), len(digital_data), expected_samples)
        samples: List[Tuple[float, float, float]] = []
        for index in range(sample_count):
            digital_word = digital_data[index]
            di0 = self._digital_high_level if (digital_word & 0x1) else 0.0
            di1 = self._digital_high_level if (digital_word & 0x2) else 0.0
            samples.append((di0, di1, analog_data[index]))

        return samples

    def close(self) -> None:
        try:
            self._device.close()
        except Exception:  # pragma: no cover - cleanup best effort
            pass


class SimulatedDigilentInterface(BaseDigilentInterface):
    """Simulation backend that produces deterministic example data."""

    def __init__(self, config: Optional[DigilentConfiguration] = None) -> None:
        if config is None:
            config = DigilentConfiguration()
        self.sample_rate = float(config.sample_rate)
        self._digital_high_level = float(config.digital_high_level)
        self._phase = 0.0

    def configure(self, sample_rate: Optional[float] = None) -> None:
        if sample_rate is not None:
            self.sample_rate = float(sample_rate)

    def acquire(self, duration_seconds: float) -> Sequence[Tuple[float, float, float]]:
        duration_seconds = max(duration_seconds, 0.0)
        sample_count = int(math.ceil(duration_seconds * self.sample_rate))
        if sample_count <= 0:
            return []

        t = np.linspace(0.0, duration_seconds, sample_count, endpoint=False)
        analog = 1.25 + 0.75 * np.sin(2 * math.pi * (1.0 * t + self._phase))
        di0_mask = np.sin(2 * math.pi * (0.5 * t + self._phase)) > 0
        di1_mask = np.sin(2 * math.pi * (0.25 * t + self._phase + 0.1)) > 0
        samples = [
            (
                self._digital_high_level if di0_mask[i] else 0.0,
                self._digital_high_level if di1_mask[i] else 0.0,
                float(analog[i]),
            )
            for i in range(sample_count)
        ]
        self._phase = (self._phase + duration_seconds) % 1.0
        return samples

    def close(self) -> None:
        pass


def create_digilent_interface(config: Optional[DigilentConfiguration], simulate: bool = False) -> BaseDigilentInterface:
    if simulate:
        return SimulatedDigilentInterface(config)

    if config is None:
        config = DigilentConfiguration()

    return RealDigilentInterface(config)
