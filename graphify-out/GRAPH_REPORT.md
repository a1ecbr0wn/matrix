# Graph Report - matrix  (2026-08-25)

## Corpus Check
- Corpus is ~11,779 words - fits in a single context window. You may not need a graph.

## Summary
- 408 nodes · 907 edges · 20 communities
- Extraction: 98% EXTRACTED · 2% INFERRED · 0% AMBIGUOUS · INFERRED: 16 edges (avg confidence: 0.88)
- Token cost: 48,527 input · 0 output

## Community Hubs (Navigation)
- Core App Framework
- Football App
- Weather App & Fixtures
- Hardware Bootstrap & Config
- App Cycling State
- App Registry & World Clock
- Rendering & Compositor
- Trains App
- Tube App
- Bus App
- Display Scheduling & Renderer
- Time Formatting & Timezone
- Scroll State
- Project Docs & Dependencies

## God Nodes (most connected - your core abstractions)
1. `FootballApp` - 29 edges
2. `AppCycler` - 26 edges
3. `TubeApp` - 24 edges
4. `TrainsApp` - 23 edges
5. `WeatherApp` - 23 edges
6. `BusApp` - 21 edges
7. `App` - 19 edges
8. `build_app()` - 19 edges
9. `NoDataMarquee` - 17 edges
10. `_app_showing()` - 17 edges

## Surprising Connections (you probably didn't know these)
- `pygame` --semantically_similar_to--> `Adafruit Matrix Portal S3`  [INFERRED] [semantically similar]
  requirements-dev.txt → AGENTS.md
- `test_build_bus_uses_shared_tfl_key()` --uses--> `BusApp`  [INFERRED]
  tests/test_app_registry.py → matrix_apps/apps/bus.py
- `test_build_football()` --uses--> `FootballApp`  [INFERRED]
  tests/test_app_registry.py → matrix_apps/apps/football.py
- `test_build_trains()` --uses--> `TrainsApp`  [INFERRED]
  tests/test_app_registry.py → matrix_apps/apps/trains.py
- `test_build_tube()` --uses--> `TubeApp`  [INFERRED]
  tests/test_app_registry.py → matrix_apps/apps/tube.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Matrix Display Project Tech Stack** — agents_matrix_display_project, agents_adafruit_matrix_portal_s3, agents_circuitpython, agents_adafruit_matrixportal_library, agents_openweathermap_api [EXTRACTED 1.00]

## Communities (20 total, 0 thin omitted)

### Community 0 - "Core App Framework"
Cohesion: 0.08
Nodes (27): App, Fetch/refresh any data this app needs. `session` is an adafruit_requests…, Common interface for every cycling (and the fixed local clock) app.…, False to drop this app out of the cycle entirely for now, rather than show an…, Cycling apps return an AppFrame (core.draw_commands): `icon` is one Icon or…, centered_x(), x that centers `text` within `viewport_width` (0 if it doesn't fit). Bottom-…, text_pixel_width() (+19 more)

### Community 1 - "Football App"
Cohesion: 0.09
Nodes (34): FootballApp, _match_text(), _parse_kickoff(), The big row's text, or None to leave it blank., Parse API-Football's ISO 8601 kickoff into an aware UTC datetime., Next fixture / live score for one configured team. Not tied to any specific…, _app_showing(), FakeResponse (+26 more)

### Community 2 - "Weather App & Fixtures"
Cohesion: 0.09
Nodes (24): OpenWeatherMap current conditions for a configured location., WeatherApp, _FakeResponse, FakeTestSession, Canned network responses for the simulator's `test_mode` config key. Lets apps…, A session-like object whose get() returns realistic canned data instead of…, test_get_cycles_through_all_weather_conditions(), test_get_raises_for_unregistered_url() (+16 more)

### Community 3 - "Hardware Bootstrap & Config"
Cohesion: 0.10
Nodes (25): build_app_list(), load_base_config(), main(), os_getenv_ip(), LocalClockApp, Fixed top-left clock box (see core.layout) — always visible, never part of the…, load_local_clock(), deep_merge_config() (+17 more)

### Community 4 - "App Cycling State"
Cohesion: 0.14
Nodes (19): AppCycler, _has_content(), Cycles through a schedule-filtered subset of app_list, one app at a time. Each…, Apps may opt out of their slot when they have nothing worth showing…, ContentlessApp, FakeApp, An app that opts out of its slot (App.has_content) — e.g. football with no…, test_app_without_content_is_dropped_from_rotation() (+11 more)

### Community 5 - "App Registry & World Clock"
Cohesion: 0.11
Nodes (24): apply_schedule(), Set cycle_seconds/active_days/active_start_hour/active_end_hour on `app` from…, One world_clock cycle entry — any number of instances may be configured., WorldClockApp, build_app(), _build_bus(), _build_football(), _build_trains() (+16 more)

### Community 6 - "Rendering & Compositor"
Cohesion: 0.12
Nodes (16): glyph_dimensions(), glyph_pixels(), Yield (col, row) for each lit pixel of char's glyph, blank glyph if unknown., icon_layer_colors(), icon_pixels(), Yield (col, row) for each pixel of the named icon lit on `layer` (a glyph digit…, {layer digit: hex colour} for every layer the named icon uses — the icon's own…, _color() (+8 more)

### Community 7 - "Trains App"
Cohesion: 0.17
Nodes (19): _bucket_from_services(), Derive a GOOD/MINOR/SEVERE bucket for the route from its next scheduled…, National Rail service status between two stations, bucketed to…, TrainsApp, _board(), FakeResponse, FakeSession, test_all_on_time_is_good() (+11 more)

### Community 8 - "Tube App"
Cohesion: 0.18
Nodes (19): _bucket(), TfL Line Status for a configured line, bucketed to GOOD/MINOR/SEVERE — the…, TubeApp, FakeResponse, FakeSession, _line(), test_first_request_failure_keeps_placeholder(), test_good_service_maps_to_good() (+11 more)

### Community 9 - "Bus App"
Cohesion: 0.19
Nodes (14): BusApp, TfL bus arrivals for a configured stop — the two soonest, by route., FakeResponse, FakeSession, test_empty_predictions_shows_placeholder(), test_fewer_than_two_predictions_renders_only_what_is_available(), test_first_request_failure_keeps_placeholder(), test_render_before_first_update_shows_no_data_placeholder() (+6 more)

### Community 10 - "Display Scheduling & Renderer"
Cohesion: 0.18
Nodes (13): _hour_in_window(), is_app_active(), is_display_off(), _parse_color(), Draws the local clock, current cycling app, and indicator dots onto the…, # TODO: real pixel icon bitmaps; placeholder label until then., Renderer, test_active_days_filters_by_weekday() (+5 more)

### Community 11 - "Time Formatting & Timezone"
Cohesion: 0.23
Nodes (12): colon_visible(), format_hh_mm(), Blink once per second: colon on during even seconds, off during odd., weekday_abbreviation(), to_local(), test_colon_visible_blinks_once_per_second(), test_format_hh_mm_colon_hidden(), test_format_hh_mm_midnight_rollover() (+4 more)

### Community 12 - "Scroll State"
Cohesion: 0.24
Nodes (9): Tracks the horizontal scroll offset of a text label that is wider than its…, ScrollState, test_advance_is_noop_when_no_scroll_needed(), test_advance_moves_offset_left(), test_advance_wraps_when_text_scrolls_fully_offscreen(), test_exit_margin_delays_wrap_past_text_width(), test_exit_margin_wraps_once_extra_distance_cleared(), test_no_scroll_needed_when_text_fits() (+1 more)

### Community 13 - "Project Docs & Dependencies"
Cohesion: 0.29
Nodes (8): Adafruit Matrix Portal S3, Adafruit MatrixPortal library (battle-tested), CircuitPython (chosen over Rust for fast iteration on low-refresh display), Matrix Display Project, Obsidian knowledge vault (projects/matrix spec location), OpenWeatherMap free API, pygame, pytest

## Knowledge Gaps
- **4 isolated node(s):** `OpenWeatherMap free API`, `Obsidian knowledge vault (projects/matrix spec location)`, `pytest`, `pygame`
  These have ≤1 connection - possible missing edges or undocumented components.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `AppCycler` connect `App Cycling State` to `Hardware Bootstrap & Config`, `Rendering & Compositor`?**
  _High betweenness centrality (0.113) - this node is a cross-community bridge._
- **Why does `FootballApp` connect `Football App` to `Core App Framework`, `App Registry & World Clock`?**
  _High betweenness centrality (0.088) - this node is a cross-community bridge._
- **Why does `App` connect `Core App Framework` to `Football App`, `Weather App & Fixtures`, `Hardware Bootstrap & Config`, `App Registry & World Clock`, `Trains App`, `Tube App`, `Bus App`, `Time Formatting & Timezone`?**
  _High betweenness centrality (0.074) - this node is a cross-community bridge._
- **What connects `OpenWeatherMap free API`, `Obsidian knowledge vault (projects/matrix spec location)`, `pytest` to the rest of the system?**
  _4 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Core App Framework` be split into smaller, more focused modules?**
  _Cohesion score 0.07622504537205081 - nodes in this community are weakly interconnected._
- **Should `Football App` be split into smaller, more focused modules?**
  _Cohesion score 0.08687943262411348 - nodes in this community are weakly interconnected._
- **Should `Weather App & Fixtures` be split into smaller, more focused modules?**
  _Cohesion score 0.08906882591093117 - nodes in this community are weakly interconnected._