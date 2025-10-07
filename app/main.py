"""Main entry point for the Digilent + Zaber automation UI."""
from __future__ import annotations

import argparse
import csv
import queue
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import messagebox, ttk

from app.hardware.digilent_interface import (
    BaseDigilentInterface,
    DigilentConfiguration,
    DigilentInterfaceError,
    create_digilent_interface,
)
from app.hardware.zaber_controller import (
    BaseZaberController,
    ZaberConfiguration,
    ZaberControllerError,
    create_zaber_controller,
)


LOG_HEADERS = [
    "Computer Time",
    "Zaber Absolute Position in mm",
    "Digilent DI0 V",
    "Digilent DI1 V",
    "Digilent CH1 V",
]


@dataclass
class ApplicationConfig:
    """Configuration parsed from CLI arguments."""

    simulate_hardware: bool
    zaber_port: Optional[str]
    zaber_baud: int
    digilent_index: int
    digital_high_level: float
    sample_rate: float
    log_directory: Path


class DataLogger:
    """Helper responsible for writing measurement logs to disk."""

    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = directory / f"zaber_digilent_log_{timestamp}.txt"
        self._file = self.path.open("w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        self._writer.writerow(LOG_HEADERS)

    def log_sample(
        self,
        timestamp: datetime,
        position_mm: float,
        di0_volts: float,
        di1_volts: float,
        ch1_volts: float,
    ) -> None:
        time_string = timestamp.strftime("%H:%M:%S.%f")[:-1]
        self._writer.writerow(
            [
                time_string,
                f"{position_mm:.3f}",
                f"{di0_volts:.5f}",
                f"{di1_volts:.5f}",
                f"{ch1_volts:.5f}",
            ]
        )

    def close(self) -> None:
        self._file.close()


class Application(tk.Tk):
    """Tkinter based user interface."""

    def __init__(self, config: ApplicationConfig) -> None:
        super().__init__()
        self.title("Zaber & Digilent Test Controller")
        self.resizable(False, False)

        self._config = config
        self._event_queue: "queue.Queue[dict]" = queue.Queue()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._logger: Optional[DataLogger] = None

        self._zaber = self._initialize_zaber()
        self._digilent = self._initialize_digilent()

        self._build_ui()
        self._schedule_queue_processing()
        self.protocol("WM_DELETE_WINDOW", self._handle_close)

    # ------------------------------------------------------------------
    # Initialization helpers
    # ------------------------------------------------------------------
    def _initialize_zaber(self) -> BaseZaberController:
        simulate = self._config.simulate_hardware
        configuration: Optional[ZaberConfiguration] = None
        if not simulate and self._config.zaber_port:
            configuration = ZaberConfiguration(
                port=self._config.zaber_port,
                baud_rate=self._config.zaber_baud,
            )
        elif not simulate:
            messagebox.showwarning(
                "Zaber configuration",
                "No serial port was provided. The application will fall back to simulated Zaber hardware.",
            )
            simulate = True

        try:
            return create_zaber_controller(configuration, simulate=simulate)
        except ZaberControllerError as exc:
            messagebox.showerror("Zaber initialization failed", str(exc))
            return create_zaber_controller(None, simulate=True)

    def _initialize_digilent(self) -> BaseDigilentInterface:
        simulate = self._config.simulate_hardware
        configuration = DigilentConfiguration(
            device_index=self._config.digilent_index,
            sample_rate=self._config.sample_rate,
            digital_high_level=self._config.digital_high_level,
        )
        try:
            return create_digilent_interface(configuration, simulate=simulate)
        except DigilentInterfaceError as exc:
            messagebox.showerror("Digilent initialization failed", str(exc))
            return create_digilent_interface(configuration, simulate=True)

    # ------------------------------------------------------------------
    # UI creation
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        padding = {"padx": 8, "pady": 4}

        main_frame = ttk.Frame(self)
        main_frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(main_frame, text="Start Position (mm):").grid(row=0, column=0, sticky="e", **padding)
        self._start_var = tk.StringVar(value="0.0")
        ttk.Entry(main_frame, textvariable=self._start_var, width=12).grid(row=0, column=1, **padding)

        ttk.Label(main_frame, text="End Position (mm):").grid(row=1, column=0, sticky="e", **padding)
        self._end_var = tk.StringVar(value="10.0")
        ttk.Entry(main_frame, textvariable=self._end_var, width=12).grid(row=1, column=1, **padding)

        ttk.Label(main_frame, text="Step Increment (mm):").grid(row=2, column=0, sticky="e", **padding)
        self._step_var = tk.StringVar(value="1.0")
        ttk.Entry(main_frame, textvariable=self._step_var, width=12).grid(row=2, column=1, **padding)

        ttk.Label(main_frame, text="Delay per Step (ms):").grid(row=3, column=0, sticky="e", **padding)
        self._delay_var = tk.StringVar(value="1000")
        ttk.Entry(main_frame, textvariable=self._delay_var, width=12).grid(row=3, column=1, **padding)

        ttk.Label(main_frame, text="Latest Position (mm):").grid(row=0, column=2, sticky="e", **padding)
        self._current_position_var = tk.StringVar(value="0.000")
        ttk.Label(main_frame, textvariable=self._current_position_var, width=14).grid(row=0, column=3, sticky="w", **padding)

        ttk.Label(main_frame, text="DI0 (V):").grid(row=1, column=2, sticky="e", **padding)
        self._di0_var = tk.StringVar(value="0.00000")
        ttk.Label(main_frame, textvariable=self._di0_var, width=14).grid(row=1, column=3, sticky="w", **padding)

        ttk.Label(main_frame, text="DI1 (V):").grid(row=2, column=2, sticky="e", **padding)
        self._di1_var = tk.StringVar(value="0.00000")
        ttk.Label(main_frame, textvariable=self._di1_var, width=14).grid(row=2, column=3, sticky="w", **padding)

        ttk.Label(main_frame, text="CH1 (V):").grid(row=3, column=2, sticky="e", **padding)
        self._ch1_var = tk.StringVar(value="0.00000")
        ttk.Label(main_frame, textvariable=self._ch1_var, width=14).grid(row=3, column=3, sticky="w", **padding)

        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=4, pady=(8, 0))

        self._start_button = ttk.Button(button_frame, text="Start Test", command=self._start_test)
        self._start_button.grid(row=0, column=0, padx=5)

        self._stop_button = ttk.Button(button_frame, text="Stop", command=self._stop_test, state=tk.DISABLED)
        self._stop_button.grid(row=0, column=1, padx=5)

        ttk.Label(main_frame, text="Log file:").grid(row=5, column=0, sticky="e", **padding)
        self._log_path_var = tk.StringVar(value="No test started.")
        ttk.Label(main_frame, textvariable=self._log_path_var, width=60).grid(row=5, column=1, columnspan=3, sticky="w", **padding)

        self._status_var = tk.StringVar(value="Idle")
        ttk.Label(main_frame, textvariable=self._status_var).grid(row=6, column=0, columnspan=4, pady=(12, 0))

    # ------------------------------------------------------------------
    # UI callbacks
    # ------------------------------------------------------------------
    def _start_test(self) -> None:
        if self._worker and self._worker.is_alive():
            messagebox.showinfo("Test running", "A test is already in progress.")
            return

        try:
            start = float(self._start_var.get())
            end = float(self._end_var.get())
            step = float(self._step_var.get())
            delay_ms = float(self._delay_var.get())
        except ValueError:
            messagebox.showerror("Invalid input", "Please enter valid numeric values for all fields.")
            return

        if step == 0:
            messagebox.showerror("Invalid step", "Step increment must be non-zero.")
            return

        if delay_ms < 0:
            messagebox.showerror("Invalid delay", "Delay must be zero or positive.")
            return

        if (end > start and step <= 0) or (end < start and step >= 0):
            messagebox.showerror(
                "Invalid step direction",
                "The step increment must move the stage towards the end position.",
            )
            return

        self._stop_event.clear()
        self._status_var.set("Running test...")
        self._start_button.configure(state=tk.DISABLED)
        self._stop_button.configure(state=tk.NORMAL)

        self._worker = threading.Thread(
            target=self._execute_test,
            args=(start, end, step, delay_ms / 1000.0),
            daemon=True,
        )
        self._worker.start()

    def _stop_test(self) -> None:
        if self._worker and self._worker.is_alive():
            self._status_var.set("Stopping test...")
            self._stop_event.set()

    def _handle_close(self) -> None:
        if self._worker and self._worker.is_alive():
            if not messagebox.askyesno("Test running", "A test is running. Stop it and exit?"):
                return
            self._stop_event.set()
            self._worker.join()

        try:
            self._zaber.close()
        finally:
            self._digilent.close()
            if self._logger is not None:
                self._logger.close()
        self.destroy()

    # ------------------------------------------------------------------
    # Background execution
    # ------------------------------------------------------------------
    def _execute_test(self, start: float, end: float, step: float, delay_seconds: float) -> None:
        self._logger = DataLogger(self._config.log_directory)
        self._event_queue.put({"type": "log", "path": str(self._logger.path)})

        try:
            positions = self._generate_positions(start, end, step)
            if not positions:
                raise ValueError("No positions to move to. Check the start/end/step values.")

            self._zaber.move_absolute(positions[0])
            current_position = self._zaber.get_position()
            self._event_queue.put({"type": "position", "position": current_position})

            for position in positions:
                if self._stop_event.is_set():
                    break

                if abs(self._zaber.get_position() - position) > 1e-4:
                    self._zaber.move_absolute(position)

                current_position = self._zaber.get_position()
                self._event_queue.put({"type": "position", "position": current_position})

                measurement_start = datetime.now()
                samples = self._digilent.acquire(delay_seconds)
                for index, (di0, di1, ch1) in enumerate(samples):
                    timestamp = measurement_start + timedelta(seconds=index / self._digilent.sample_rate)
                    self._logger.log_sample(timestamp, current_position, di0, di1, ch1)

                if samples:
                    last_di0, last_di1, last_ch1 = samples[-1]
                    self._event_queue.put(
                        {
                            "type": "measurements",
                            "position": current_position,
                            "di0": last_di0,
                            "di1": last_di1,
                            "ch1": last_ch1,
                        }
                    )

                time.sleep(0.01)

            success = not self._stop_event.is_set()
            self._event_queue.put({"type": "complete", "success": success})
        except Exception as exc:  # pragma: no cover - runtime safeguard
            self._event_queue.put({"type": "error", "message": str(exc)})
        finally:
            if self._logger is not None:
                self._logger.close()
                self._logger = None

    @staticmethod
    def _generate_positions(start: float, end: float, step: float) -> list[float]:
        positions: list[float] = []
        if step > 0:
            current = start
            while current <= end + 1e-9:
                positions.append(round(current, 6))
                current += step
        else:
            current = start
            while current >= end - 1e-9:
                positions.append(round(current, 6))
                current += step
        return positions

    def _schedule_queue_processing(self) -> None:
        self.after(100, self._process_event_queue)

    def _process_event_queue(self) -> None:
        while True:
            try:
                event = self._event_queue.get_nowait()
            except queue.Empty:
                break

            event_type = event.get("type")
            if event_type == "measurements":
                self._update_measurements(
                    position=event["position"],
                    di0=event["di0"],
                    di1=event["di1"],
                    ch1=event["ch1"],
                )
            elif event_type == "position":
                self._current_position_var.set(f"{event['position']:.3f}")
            elif event_type == "log":
                self._log_path_var.set(event["path"])
            elif event_type == "complete":
                if event.get("success"):
                    self._status_var.set("Test completed successfully.")
                else:
                    self._status_var.set("Test stopped by user.")
                self._start_button.configure(state=tk.NORMAL)
                self._stop_button.configure(state=tk.DISABLED)
            elif event_type == "error":
                self._status_var.set(f"Error: {event['message']}")
                messagebox.showerror("Test failed", event["message"])
                self._start_button.configure(state=tk.NORMAL)
                self._stop_button.configure(state=tk.DISABLED)
        self.after(100, self._process_event_queue)

    def _update_measurements(self, position: float, di0: float, di1: float, ch1: float) -> None:
        self._current_position_var.set(f"{position:.3f}")
        self._di0_var.set(f"{di0:.5f}")
        self._di1_var.set(f"{di1:.5f}")
        self._ch1_var.set(f"{ch1:.5f}")


# ----------------------------------------------------------------------
# CLI handling
# ----------------------------------------------------------------------

def parse_args() -> ApplicationConfig:
    parser = argparse.ArgumentParser(description="Automate a Zaber stage and Digilent Discovery 3 acquisition.")
    parser.add_argument("--simulate-hardware", action="store_true", help="Use simulated hardware backends.")
    parser.add_argument("--zaber-port", type=str, default=None, help="Serial port for the Zaber stage (e.g. COM3).")
    parser.add_argument("--zaber-baud", type=int, default=115200, help="Baud rate for the Zaber stage.")
    parser.add_argument("--digilent-index", type=int, default=0, help="Index of the Digilent device to open.")
    parser.add_argument(
        "--digital-high-level",
        type=float,
        default=3.3,
        help="Voltage value to associate with a digital HIGH input (volts).",
    )
    parser.add_argument(
        "--sample-rate",
        type=float,
        default=10_000.0,
        help="Acquisition sample rate in Hz for Digilent measurements.",
    )
    parser.add_argument(
        "--log-directory",
        type=Path,
        default=Path("logs"),
        help="Directory where measurement logs will be stored.",
    )

    args = parser.parse_args()
    return ApplicationConfig(
        simulate_hardware=args.simulate_hardware,
        zaber_port=args.zaber_port,
        zaber_baud=args.zaber_baud,
        digilent_index=args.digilent_index,
        digital_high_level=args.digital_high_level,
        sample_rate=args.sample_rate,
        log_directory=args.log_directory,
    )


def main() -> None:
    config = parse_args()
    app = Application(config)
    app.mainloop()


if __name__ == "__main__":
    main()
