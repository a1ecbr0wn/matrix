## Matrix Display Project

**Objective:** Build weather/clock ticker on 64x32 RGB matrix using Adafruit Matrix Portal S3.

**Current Phase:** Board verification (software complete and tested on desktop; not yet run on the board)

**Stack:** Adafruit Matrix Portal S3 + CircuitPython

**Key Decisions:**
- CircuitPython (not Rust) for fast iteration on low-refresh display
- Drive the panel directly with CircuitPython's built-in `rgbmatrix`, `framebufferio` and `displayio` (no `adafruit_matrixportal` library)
- OpenWeatherMap free API for weather

**Spec:** The spec is in the Obsidian `knowledge` vault at `projects/matrix/`

**Blockers:** None

**Next:** Copy the files to the board (see the setup instructions) → boot without import errors → check local time, fonts and each app's data (Phase 4 of the Board Compatibility spec)

