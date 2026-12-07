# Protocol notes

These are observations from USB captures of the vendor software talking to
the board (see [How it works](how-it-works.md) for the capture format). They
are not a specification, and nothing here is needed to use this project.
Statements marked *verified* hold for every packet in the captures made so far
(10 MainTop jobs and 12 calibration-tool prints, about 144,000 packets); [`native/xhgprint verify`](../native) checks them. The rest
is interpretation.

## USB

- Device `2408:0003`, manufacturer string `PRINTER`, product `aPRINTER`,
  USB 2.0 high speed, one configuration, one interface.
- Four bulk endpoints of 512 bytes: `0x02` OUT, `0x04` OUT, `0x86` IN,
  `0x88` IN. The software only uses `0x02` (pipe 0) and `0x86` (pipe 2).
- No firmware download: the board runs its own firmware and does not
  re-enumerate.

## Packet header (verified)

Every packet, in both directions, starts with 32 bytes (16-bit fields are
little-endian):

| bytes | command / answer | print data |
|---|---|---|
| 0–11 | `cd ab 38 ec 2b b9 ae 7c 99 98 f0 c2` | same |
| 12–15 | `35 dc aa 0b` | `35 dc b5 85` |
| 16–17 | `08 f0` | `01 f0` first, `04 f0` middle, `02 f0` last packet of a pass |
| 18–21 | sequence number (u32) | 18–19 sequence number, 20–21 packet index in the pass |
| 22–23 | `2f 00` (payload words − 1) | payload words − 1 |
| 24–25 | `01 00` | number of packets in the pass |
| 26–29 | `00 00 2f 00` | total payload words of the pass (u32, high word first) |
| 30–31 | checksum: sum of the 15 words in bytes 0–29 | same |

## Commands and answers

- Commands are 128-byte writes on endpoint `0x02`; the board answers each one
  with a 128-byte read on `0x86`. *Verified:* bytes 32–125 are the payload,
  bytes 126–127 are the sum of the 63 words in bytes 0–125.
- The host numbers its commands. MainTop starts at 1 for every job, the
  calibration tool keeps counting. The board numbers its answers separately.
- A command payload starts with the opcode (u16) and `31 86` (always).

| opcode | meaning |
|---|---|
| 1 | query or setting; the sub-command is the byte at payload offset 6: `0x30` hello (on connect), `0x31`, `0x32`, `0x45` queries, `0x35` job parameters (probably width, resolutions, bits per pixel, number of colours), `0x46`/`0x47` settings written by the calibration tool. `0x47` writes one byte at payload offset 8; the answer to `0x31` reports it back at payload offset 20 (it moved from 22 to 21 while the bidirectional alignment was being calibrated, so probably that value) |
| 2 | prepare; contains a value that counts seconds, probably a job id |
| 3 | start |
| 4 | pass: announces a pass and its byte count; the print data follows |
| 9 | end of job |

An answer starts with: the opcode or sub-command it answers, a status (1 =
ok), an unknown word, a state, and for passes the number of passes received
and done. While the board is busy it sends empty answers (opcode 0), which the
host reads away. An answer with status 2 to a query means "ask again".

The state word, as seen so far: `0x00` after switching on, `0x0d` after a job
until the board has been idle for a few minutes, then `0x02`. Status 0 to a
query is a refusal. The board refused the hello (`0x30`) shortly after
switching on and right after a job; asked again a little later, it answered.
The vendor software only sends the hello when it connects.

## A print job (verified)

1. Queries `0x45` and `0x35` (the calibration tool sends a few more).
2. Prepare: the host keeps reading until the answer to opcode 2 arrives.
3. Start.
4. For each pass: the pass command, then the print data (none when the byte
   count is 0), then one answer. Status 1 with the pass number: accepted.
   Status 0 means the board's buffer is full: the vendor software waits
   300 ms and sends the same pass command and data again. In a long job this
   happens for most passes, so a job of 60 MB moves 168 MB over USB.
5. End.

Besides the byte count and pass number, the pass command describes the pass.
Seen so far (meaning not certain): u32 at offset 32 and 36 (paper feed?),
u16 at 44 and 54 (`30000`, speed?), u16 at 46, 48 and 50 (carriage positions;
46 is where the previous pass ended), byte 56 the direction (passes alternate
0 and 1 in bidirectional printing).

## Print data

- *Verified:* the data of a pass is cut into packets of 8192 bytes: header,
  up to 8128 bytes of data, padding. Up to 7 packets go in one USB transfer.
  The last packet of a pass is not padded unless it is the 7th of a transfer;
  the vendor software then pads with stale buffer contents.
- The data is not compressed. Each byte holds three 2-bit drop sizes
  (bits 0–5; bits 6–7 are never used); the data repeats with a period of
  180 bytes, the number of nozzles per row of an XP600. Which colour sits in
  which bits, and in which order the nozzles and columns follow, is not
  decoded yet.
- A test job of 20 MB took 11.7 s on a dry run, with a peak of 3.3 MB/s. The
  board paces the transfer with its answers, so the data rate follows the
  carriage, not the USB bus.

## Still unknown

- The meaning of most job parameters (sub-command `0x35`) and pass fields.
- How the image is spread over nozzles, colours and passes (weaving).
- Colour management and halftoning: done by MainTop and its curve.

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
