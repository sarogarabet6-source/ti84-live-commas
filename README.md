# ti84-live-commas

Thousands separators on the **TI-84 Plus CE** home screen, **while you type**: `1234567` shows as `1,234,567`.
The separators are removed when you press ENTER, so answers are never affected.

## Install (for calculator users)

1. Download **`ti84-live-commas.zip`** from the [latest release](../../releases/latest) and unzip it.
2. Open [TI Connect CE](https://education.ti.com/en/products/computer-software/ti-connect-ce-sw), connect the calculator, and drag
   **`clibs.8xg`**, **`CAPNHOOK.8xv`** and **`COMMAKEY.8xp`** onto it. Skip the first two if you already have them.
3. On the calculator: **PRGM → COMMAKEY → ENTER**. It says *Live commas: ON*. Run it again to turn it off.

**Needs OS 5.4 or older** (check with **2nd MEM → 1:About**). OS 5.5+ blocks assembly/C programs unless you use
[arTIfiCE](https://yvantt.github.io/arTIfiCE/). The zip's `INSTALL.txt` has the same steps plus troubleshooting.

No OS 5.4 or older? The zip also has two TI-BASIC programs that work on any OS:

| Program | What it does |
|---|---|
| `LIVECALC.8xp` | A calculator screen that adds commas live while you type (ENTER = answer, DEL, CLEAR, MODE = quit). |
| `COMMA.8xp` | Formats `Ans` with commas: `1234567.89:prgmCOMMA` → `1,234,567.89`. |

### Known limits

- **Classic mode:** commas update while you type at the end of a number. After editing in the middle (e.g. DEL)
  they catch up the next time you type at the end. MathPrint, the default, handles every edit.
- **Lists:** a separator can look like the list's own comma. `{1,2345}` shows as `{1,2,345}` but is still `{1 2345}`.
- **Answers** are shown without commas. [commandz0/commas](https://github.com/commandz0/commas) adds them, and it was
  tested alongside COMMAKEY. It works in Classic mode; in MathPrint it shows only the first digit until a few
  calculations have been done (its issue #1).

## How it works

COMMAKEY installs two hooks through [capnhook](https://github.com/commandz0/capnhook):

- A **raw key hook** runs on every digit, `.`, DEL and ENTER on the home screen. It rebuilds the separators in the
  number around the cursor so they are correct after the OS handles the key, and strips them all on ENTER.
- A **token hook** shows the separator token, `;` (`BB D6`, never valid in an expression), as `,` on the home screen only.

The key hook's main body is copied into `cursorImage` (safe RAM) on each relevant key, because capnhook stores hooks at
an address that isn't known in advance. Source: [`addon/src/hook.s`](addon/src/hook.s) and [`addon/src/main.c`](addon/src/main.c).

## For developers

### Building

GitHub Actions builds everything on every push (download the `ti84-live-commas` artifact from the run), and pushing a
`v*` tag publishes a release with the zip.

To build locally, install [CEdev v15](https://github.com/CE-Programming/toolchain/releases), download `capnhook.h` from
[capnhook v1.1](https://github.com/commandz0/capnhook/releases/tag/v1.1) into `addon/src/`, and run `make -C addon`.
TI-BASIC programs: `python ti84.py build programs/COMMA.txt`.

### ti84.py: USB link tool

A small command-line link tool for the TI-84 Plus CE that doesn't need TI Connect.
It needs Python 3 and `pip install pyusb libusb-package`, and the calculator must use the WinUSB/libusb driver
(TI Connect CE's driver works on Windows). Close TI Connect CE while using it.

```
python ti84.py info                 # model, OS version, memory, battery
python ti84.py ls                   # list programs/variables
python ti84.py send FILE...         # .8xp/.8xv/... files, or TI-BASIC .txt (tokenized for you); --archive
python ti84.py get NAME... [-d DIR] # copy variables from the calculator
python ti84.py rm NAME...           # delete variables
python ti84.py watch FILE.txt       # re-send a TI-BASIC program every time you save it
python ti84.py screenshot [OUT.png]
python ti84.py build FILE.txt       # make a .8xp without the calculator
python ti84.py run NAME             # start a program by pressing PRGM/ENTER remotely (see note)
python ti84.py dump-rom OUT.rom     # copy your calculator's ROM, for the CEmu emulator
```

Keys sent over USB (`run`) skip TI-OS's key hooks, so COMMAKEY doesn't add commas to them. Start COMMAKEY
itself from the calculator's keypad: a remote start showed "Done" without turning it on.

`dump-rom` runs CEmu's dumper on the calculator. It needs about 750 KB of free Archive. With a full Archive,
TI-OS asks "Garbage Collect?" before most chunks; answer Yes each time, and it cannot be cancelled once started.

### Emulator tests

```
python tests/emutest.py ROM OUTDIR clibs.8xg CAPNHOOK.8xv addon/bin/COMMAKEY.8xp --steps=tests/typing.steps.py [--classic]
```

This runs CEdev's `cemu-autotester` with your own ROM (from `dump-rom`) and saves a screenshot after each step.
`tests/montage.py` combines them into one sheet. `tests/answers.steps.py` also needs `COMMAS.8xp` from commandz0/commas.

## Credits and licenses

This project is MIT-licensed ([LICENSE](LICENSE)). Bundled and referenced third-party parts keep their own
licenses; see [THIRD_PARTY.md](THIRD_PARTY.md). `tools/DUMP.8xp` is GPL-3.0 (from CEmu). No ROM or OS images are included.
