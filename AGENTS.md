# SimpleTracker

- Scope: KiCad hardware in `hardware/` and STM32F042G6U6 firmware in `firmware/` only. The PC/Android application lives in the separate [SimpleSuite](https://github.com/miket6000/SimpleSuite) repo.
- Tests use `pytest` (`tests/unit` host-side and `tests/hil` hardware-in-loop). No lint/typecheck/CI config exists; also verify with a clean firmware build (`cd firmware && make clean && make`).

## Development workflow

- Common developer commands are wrapped by `just`. Install `just` (Debian/Ubuntu: `sudo apt install just`) and run `just --list`. Recipes:
  - `just setup` — install the ARM toolchain and programming/debugging tools.
  - `just build` / `just build test="1"` — clean firmware build, optionally `TEST=1`.
  - `just flash` / `just flash-test` — build and flash **every attached tracker** over ROM DFU via `tools/dfu_flash.py` (serial `DFU` command → `dfu-util -p <path>` → per-port hub power cycle → UID verification; `--uid <serial>` targets one unit). BOOT strap is the one-time fallback.
  - `just test` — build the host test library and run unit tests.
  - `just test-setup` — install pytest/pyserial into the user site-packages.
  - `just test-hil --hub-location=1-2 --hub-ports=1,2` — HIL smoke/power-cycle tests.
  - `just test-radio --hub-location=1-2 --hub-ports=1,2` — LoRa radio tests.
  - `just test-gps --hub-location=1-2 --hub-ports=1,2` — real-GPS release tests.
  - `just serial [port]`, `just debug`, `just debug-fancy`, and `just clean`.

## Setup and build

- `firmware/tinyusb` is a git submodule and is not checked out by default. Run `git submodule update --init --recursive` before building; the Makefile compiles TinyUSB sources directly.
- Build from `firmware/` with `make` (requires `arm-none-eabi-gcc` etc.; `make setup` apt-installs the toolchain, `dfu-util`, `openocd`, and `gdb-multiarch` on Debian/Ubuntu). Outputs: `firmware/build/firmware.{elf,hex,bin}`. `make clean` removes them.
- To flash: put the unit in ROM DFU (`DFU` serial command — replies `OK`, then detaches and re-enumerates as `0483:df11`), run `cd firmware && make program` (`dfu-util -a 0 -D build/firmware.bin -s 0x08000000`), then power-cycle the unit's hub port (`uhubctl --force`) or replug — the F04x ROM bootloader does **not** reset after the download and `dfu-util -e` is rejected, so DFU exit is always a real VBUS cycle. The `DFU` command works by erasing flash page 0 before jumping to the bootloader (AN2606: F04x soft-jumps bounce back to user flash unless the first word of user flash is erased), so the unit stays in DFU until a new image is written — a failed flash is recovered by the next VBUS cycle (empty-check → DFU).
- Fallback / one-time entry: disconnect the battery, short BOOT (`b`) to the adjacent 3V3 (`v`) pad while plugging in USB to enter DFU. Don't program option bytes (`BOOT_SEL`/`nBOOT0`) — the BOOT pin stays as recovery.
- The udev rule `/etc/udev/rules.d/99-stm32-dfu.rules` (from repo work 2026-12-10) makes `0483:df11` world-writable and ModemManager-ignored, so `dfu-util` runs unprivileged; devices enumerated before a rule change need a replug to pick it up.
- `make serial PORT=/dev/ttyACM0` (default `PORT`) streams raw USB serial and logs to `firmware/logs/serial_<timestamp>`. `make debug` uses ST-Link + OpenOCD on port 3333; `make debug_fancy` uses J-Link via tmux.

## Testing

- Host unit tests compile selected firmware C sources into `tests/unit/build/libsimpletracker_test.so` and drive them with `ctypes`. Use `just test` (or build with `just unit-build`, then run `python3 -m pytest tests/unit -q`). `pytest` is configured to skip HIL tests by default.
- HIL tests need the CH335F switched hub (`uhubctl`, default `1a86:8094`), two `cafe:4000` CDC devices, and `pyserial`. Use `just test-hil` / `just test-radio` / `just test-gps` or see `tests/README.md` for udev and direct pytest invocation examples. Use `--release` for images without `TEST=1` hooks; GPS forwarding then requires a real fix.
- `make TEST=1` (or `just build test="1"` / `just flash-test`) defines `TEST_BUILD` and adds `PING`, `HELP`, `GPSINJ` and `MODE` serial commands. Do not rely on these in release-code tests. `GPSINJ` is constrained by the 32-byte RX line, so use short synthetic GNGGA sentences.
- Unit tests use `-DUNIT_TEST -DTEST_BUILD`; reset helpers named `unit_test_reset_*()` are compiled only under `UNIT_TEST`. Changes to CubeMX-generated files must preserve those guarded blocks.

## Firmware structure and constraints

- `firmware/firmware.ioc` (STM32CubeMX, Makefile target) is the source of truth for pins/peripherals. Generated files such as `main.c`, `gpio.c`, and `spi.c` use `USER CODE` blocks; put custom code there because regenerating from the `.ioc` rewrites those files **and the Makefile**.
- The Makefile's `C_SOURCES` list is explicit except for `Core/Src/task_*.c` and `Core/Src/event_*.c`, which are wildcarded. Any other new `.c` file must be added to `C_SOURCES`, and re-added after a CubeMX regeneration.
- `firmware/Core/Src/main.c` is the application entrypoint and contains the architecture summary. The main loop calls `task_run()` then `eventDispatcher()`; new periodic work belongs in `task_*.c`, and event handlers in `event_*.c` wired through `event_processors.h`.
- Hard limits: `MAX_NUM_TASK` is 6 and `main()` already builds 6 periodic/one-shot tasks; `task_build()` returns `NULL` if no slot is free (check the result and call `Error_Handler()`), though one-shot tasks (`period == 0`) can reuse a slot after 500 ms. The event queue holds 5 entries and `eventQueue_push()` silently drops events when full.
- GNSS receiver config (`Core/Src/gps.c`): `gps_config_poll()` (called from `task_gps`, no extra task slot) re-applies the receiver's higher-dynamic profile at every boot. The FIELD UNITS are the m10-branch hardware (uBlox SAM-M10Q at **9600 baud** — `usart.c` is hand-edited; the .ioc has no USART2 baud parameter, so a CubeMX regen reverts it to 115200): the default profile sends a UBX-CFG-VALSET setting `CFG_NAVSPG_DYNMODEL` = 8 (airborne <4g) to the module RAM layer. `GPS_GNSS_PROFILE_QUECTEL=1` switches to the main-schematic LC86G ($PAIR080,3 Balloon). The GGA parser wildcardes the talker ($GP/$GN/... GGA). With the units' GPS live, paired trackers transmit telemetry ~every 2 s (every other GPS sentence, regardless of fix quality), so `tools/bench/phase5_regression.py`'s steady-state leg asserts telemetry continuity in that state and the EVT_OFFLINE watchdog only when the GPS is silent. Before opening a bench port, check `fuser /dev/ttyACM*` — other test runs (e.g. the Flutter app's bench tests) may hold it.
- The device always boots in `MODE_GROUND_STATION`; `appContext.mode = setting('m')` is commented out in `main.c`, so a stored `m` setting does not select tracker mode. Remote LoRa commands can switch it to `MODE_TRACKER`.
- USB is TinyUSB CDC: behavior lives in `Core/Src/usb.c`, `usb_descriptors.c`, and `task_usb.c`. The legacy `USB_DEVICE/` and ST Middleware files are leftovers included only for header constants (`APP_RX_DATA_SIZE` etc.); editing `usbd_*` files will not change runtime behavior.
- Serial commands are registered with `cmd_add()` in `main.c`, parsed by `Core/Src/command.c`, and implemented in `Core/Src/commands.c`. Limits: 24 registered commands, 32-byte RX line, newline-terminated; `I`/`i` toggle interactive echo/prompt, and `print()` is a no-op until CDC is connected. `help()` exists but is only registered for `TEST=1` builds. `DFU` hands the unit to the ROM DFU bootloader (`Core/Src/dfu.c`, never returns; see the "To flash" section above).
- Radio commands should push `EVENT_LORA_TX` rather than calling `LoRa_Transmit()` directly: `Core/Src/event_lora_tx.c` adds the UID prefix that peers expect. Settings are single-character labels in the runtime table (`setting.c`) and are **volatile** since Phase 1.3 of the V2 plan (the v1 flash filesystem was deleted; values fall back to the compiled defaults on boot, and `SET b` etc. validate the modulation envelope — SF/BW cells with symbol time > 24 ms are rejected with `ERR`). Label `c` is the coding rate (CRC is hardcoded off), and `FACTORY` resets settings and reboots.

## Repo artifacts

- `firmware/flash` is a tracked prebuilt ARM ELF and `firmware/openocd.pid` is a tracked debug leftover; neither is used by any make target. Real build output goes to `firmware/build/`.
- KiCad filenames contain spaces; quote paths in shell commands. `hardware/fabrication-toolkit-options.json` configures the KiCad Fabrication Toolkit plugin; there is no hardware build script.
