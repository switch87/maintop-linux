# Protocol notes

These are observations from USB captures of the vendor software talking to
the board (see [How it works](how-it-works.md) for the capture format). They
are not a specification, and nothing here is needed to use this project. They
are a starting point for anyone who wants to write a native Linux driver one
day.

## USB

- Device `2408:0003`, manufacturer string `PRINTER`, product `aPRINTER`,
  USB 2.0 high speed, one configuration, one interface.
- Four bulk endpoints of 512 bytes: `0x02` OUT, `0x04` OUT, `0x86` IN,
  `0x88` IN. The software only uses `0x02` (pipe 0) and `0x86` (pipe 2).
- No firmware download: the board runs its own firmware and does not
  re-enumerate.

## Commands and answers

- Commands are 128-byte writes on endpoint `0x02`; the board answers with a
  128-byte read on `0x86`.
- Every command and answer starts with the same 16 bytes:
  `cd ab 38 ec 2b b9 ae 7c 99 98 f0 c2 35 dc aa 0b`, followed by `08 f0`.
- The fields after that are not fully decoded. Command codes seen include
  `0x45`, `0x04` and `0x09`. The last two bytes of a command look like a
  checksum.

## Print data

- Print data goes to endpoint `0x02` in blocks of up to 57,344 bytes.
- The block header ends in `… 35 dc b5 85`, followed by `01 f0` for the
  first block of a pass and `04 f0` for the following blocks.
- After each pass the board answers with a message of type `06` (in a test
  job: 39 passes, 39 blocks starting with `01 f0`, 39 answers of type `06`).
  Type `04` answers appear at the end of the job and after some setup
  commands.
- A test job of 20 MB took 11.7 s on a dry run, with a peak of 3.3 MB/s. The
  board paces the transfer with its answers, so the data rate follows the
  carriage, not the USB bus.

## MainTop's spool format (MRL)

MainTop DTP writes the rasterised job as an MRL spool file (in
`C:\MainTop\MON\spool\`), which the Print Manager reads line by line through
`readmrln.dll`. The header consists of ESC S records with a tag byte:

| tag | content |
|---|---|
| `01` | resolution |
| `02` | width and height |
| `03`, `04` | number of colours, bits per pixel |

`xhgi.dll` checks this header before printing and refuses the job ("Please
use the correct driver version.") unless:

- the number of colours is 4 or 6,
- there are 2 bits per pixel,
- the resolution is one of 180, 360, 540, 720, 1080, 1440 dpi, or one of 300,
  600, 900, 1200, 1800, 2400 dpi.

## The curve archives (.wpk)

The `.wpk` files in a curve are archives of raw-deflate compressed entries.
Each entry starts with a name length (16-bit big-endian) and the name. Not
every entry has a `WPKF` magic. The printer plugin (`yleps4bp.wpk`) contains
`aPrinter.dll`, which loads `xhgi.dll` (`create_xhg_printer`).
