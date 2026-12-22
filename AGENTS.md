# Matrix Display Project

**Objective:** Build weather/clock ticker on 64x32 RGB matrix using Adafruit Matrix
Portal S3.

**Stack:** Adafruit Matrix Portal S3 + CircuitPython

**Key Decisions:**

- CircuitPython (not Rust) on the board, for fast iteration on a low-refresh display;
- the `matrixctl` command-line tool that controls it is Rust, in `cli/`
- Drive the panel directly with CircuitPython's built-in `rgbmatrix`, `framebufferio`
  and `displayio` (no `adafruit_matrixportal` library)
- OpenWeatherMap free API for weather

**Spec:** The spec is in the Obsidian `knowledge` vault at `projects/matrix/`
