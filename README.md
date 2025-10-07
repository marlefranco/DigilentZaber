# Digilent & Zaber Test Automation UI

This project provides a Windows-compatible Python 3.11 desktop application that coordinates a
Zaber linear stage with a Digilent Discovery 3. Users can define motor start/end positions,
step increment, and dwell time for each position through a graphical interface. During each
step the application acquires digital inputs DI0/DI1 and analog scope channel 1 at 10 kHz from
the Discovery 3 and records the combined telemetry to a comma-separated `.txt` log file.

## Features

- Tkinter-based GUI for configuring start/end positions, step increment, and dwell time.
- Motor control through the official `zaber-motion` Python library.
- Digilent Discovery 3 acquisition via the `pydwf` (WaveForms) API at 10 kHz.
- Live display of the latest Zaber position, DI0, DI1, and CH1 readings.
- Logging to timestamped CSV text files with millisecond precision timestamps and fixed formatting
  (`HH:MM:SS.00000` timestamps and three decimal places for positions).
- Optional simulation mode that generates deterministic sample data for environments without hardware.

## Prerequisites (Windows 11)

1. **Python 3.11** – install from [python.org](https://www.python.org/downloads/windows/) and ensure
   that `python` and `pip` are available on the PATH.
2. **Zaber motion library** – included in `requirements.txt`; no additional setup is required beyond
   installing the wheel.
3. **Digilent WaveForms SDK** – install the latest WaveForms package from Digilent so that `dwf.dll`
   is available to `pydwf`. Confirm that WaveForms can detect your Discovery 3 before running the app.
4. **USB connectivity** – connect the Zaber stage over USB/serial and note its COM port. Connect the
   Discovery 3 with the necessary probes/sensors for DI0, DI1, and CH1.

## Installation

```powershell
python -m pip install -r requirements.txt
```

If WaveForms is installed in a custom location, ensure that the directory containing `dwf.dll` is on the
system PATH before launching the application (for example, `setx PATH "%PATH%;C:\Program Files (x86)\Digilent\WaveForms"`).

## Running the Application

Launch the UI with the required hardware parameters:

```powershell
python -m app.main --zaber-port COM3 --zaber-baud 115200 --digilent-index 0
```

Replace `COM3` with the actual COM port assigned to the Zaber controller. The Digilent index selects which
Discovery device to open (useful when multiple devices are attached).

### Simulation Mode

To explore the interface without hardware, start the application in simulation mode:

```powershell
python -m app.main --simulate-hardware
```

The simulation produces sinusoidal sample data and a virtual Zaber position so the full workflow, including
logging, can be exercised on any machine.

## Using the UI

1. Enter the **Start Position**, **End Position**, **Step Increment**, and **Delay per Step** (in milliseconds).
2. Click **Start Test**. The stage moves to the start position, then advances towards the end position by
   the specified increment, pausing at each point for the configured delay.
3. During each dwell period the Discovery 3 captures DI0, DI1, and CH1 at 10 kHz. Values from the latest sample
   appear in the UI.
4. All measurements are logged to `logs/zaber_digilent_log_YYYYMMDD_HHMMSS.txt` with the following columns:
   `Computer Time`, `Zaber Absolute Position in mm`, `Digilent DI0 V`, `Digilent DI1 V`, `Digilent CH1 V`.
   Positions are formatted with three decimal places and the timestamp uses `HH:MM:SS.00000`.
5. Press **Stop** to abort the sequence early. A new log file is generated each time a test starts.

## Notes

- The configured 10 kHz sample rate is achieved by requesting that rate from both the analog and digital
  instruments. The actual rate is constrained by the Digilent hardware clock; the application displays the
  latest sample regardless of the exact realized rate.
- Digital inputs are reported in volts. High levels use the user-configurable `--digital-high-level` (default 3.3 V).
- Ensure that the Zaber stage is homed and the workspace is clear before starting tests; the UI does not perform
  additional safety checks beyond positioning and timing control.

## Troubleshooting

- **`Unable to load the Digilent WaveForms library`** – verify WaveForms is installed and `dwf.dll` is reachable
  via the PATH. Restarting the shell after installation can help.
- **`Unable to open Zaber serial port`** – confirm the COM port, check cables, and ensure no other software is using the
  port.
- **Logging issues** – confirm that the process has write permission to the `logs/` directory (created automatically).

## License

This project is provided as-is to demonstrate Zaber and Digilent integration for test sequencing workflows.
