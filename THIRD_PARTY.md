# Third-party components

| Component | Where it's used | License | Source |
|---|---|---|---|
| capnhook (`CAPNHOOK.8xv`, `addon/capnhook.lib`, `capnhook.h`) | COMMAKEY installs its hooks through it | MIT | https://github.com/commandz0/capnhook |
| CE C libraries (`clibs.8xg`: LibLoad and others) | runtime libraries COMMAKEY needs | BSD-2-Clause | https://github.com/CE-Programming/libraries |
| CE C/C++ toolchain (CEdev) | builds COMMAKEY (not distributed) | see its repository | https://github.com/CE-Programming/toolchain |
| CEmu ROM dumper (`tools/DUMP.8xp`) | used by `ti84.py dump-rom` | GPL-3.0 | https://github.com/CE-Programming/CEmu |
| TI-OS routine addresses and token tables | used in `addon/src/hook.s` and `ti84.py` | facts from the CE toolchain's `ti84pce.inc` and libticalcs | https://github.com/CE-Programming/toolchain, https://github.com/debrouxl/tilibs |

`addon/capnhook.lib` is capnhook's export list rewritten for the current CE toolchain's syntax.

No calculator ROM or OS image is included. `ti84.py dump-rom` makes a copy of your own calculator's ROM for local emulator testing.
