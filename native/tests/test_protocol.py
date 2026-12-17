# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the native sender. Run: python3 -m pytest native/tests

With XHG_CAPTURE=/path/to/capture_*.bin, every complete job in that capture is
also rebuilt and compared with what the vendor software sent, and the motor
steps of MainTop's passes are checked against the rule in protocol.feed_steps.
"""
import os
import struct
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import protocol as P          # noqa: E402
from xhg.jobfile import Job            # noqa: E402
from xhg.sender import Sender          # noqa: E402

# The first command MainTop sends for every job, as recorded on 2026-12-06.
RECORDED_FIRST_COMMAND = bytes.fromhex(
    "cdab38ec2bb9ae7c9998f0c235dcaa0b08f0010000002f00010000002f00ae01"
    "010031864806450001001100" + "00" * 82 + "2d90")


def test_command_matches_recording():
    payload = RECORDED_FIRST_COMMAND[32:126]
    assert P.command(1, payload) == RECORDED_FIRST_COMMAND


def test_header_checksum_is_word_sum():
    cmd = P.command(7, b"\x01\x00")
    assert struct.unpack_from("<H", cmd, 30)[0] == sum(struct.unpack_from("<15H", cmd)) & 0xFFFF
    assert struct.unpack_from("<H", cmd, 126)[0] == sum(struct.unpack_from("<63H", cmd)) & 0xFFFF


def packets_of(transfers):
    out = []
    for t in transfers:
        for off in range(0, len(t), P.PACKET_SIZE):
            out.append(t[off:off + P.PACKET_SIZE])
    return out


@pytest.mark.parametrize("n_packets", [2, 3, 7, 8, 14, 15])
def test_data_packets(n_packets):
    size = (n_packets - 1) * P.PACKET_PAYLOAD + 1000
    data = bytes((i * 7) & 0xFF for i in range(size))
    transfers = P.data_transfers(42, data)
    assert all(len(t) <= P.PACKETS_PER_TRANSFER * P.PACKET_SIZE for t in transfers)
    pk = packets_of(transfers)
    assert len(pk) == n_packets
    rebuilt = b""
    for i, p in enumerate(pk):
        kind, seq, idx, words_1, count, hi, lo, chk = struct.unpack_from("<BxHHHHHHH", p, 16)
        assert kind == (P.TYPE_FIRST if i == 0 else P.TYPE_LAST if i == n_packets - 1 else P.TYPE_MIDDLE)
        assert (seq, idx, count) == (42, i, n_packets)
        assert (hi << 16 | lo) == size // 2
        assert chk == P.checksum(p[:30])
        rebuilt += p[32:32 + 2 * (words_1 + 1)]
        if i < n_packets - 1:
            assert len(p) == P.PACKET_SIZE and p[-32:] == bytes(32)
    assert rebuilt == data
    last = pk[-1]
    assert len(last) == (P.PACKET_SIZE if n_packets % 7 == 0 else 32 + 1000)


def test_single_packet_pass_is_refused():
    with pytest.raises(P.ProtocolError):
        P.data_transfers(1, b"\0" * 100)


def test_feed_steps_like_maintop():
    # recorded on 06/12 and 07/12: COEFFICIENT 8070 at 720 and 1080 dpi, 5645 at 540 dpi
    assert P.feed_steps(107, 720, 8070, 107) == 1916
    assert P.feed_steps(107, 1080, 8070, 107) == 1277
    assert P.feed_steps(214, 1080, 8070, 107) == 2554
    assert P.feed_steps(107, 540, 5645, 107) == 3652
    assert P.feed_steps(535, 540, 5645, 107) == 18260
    assert P.feed_steps(103, 1440, 8070, 103) == 922          # predicted, not recorded


def test_feed_steps_round_up_from_six_tenths():
    assert P.feed_steps(3, 720, 8070, 107) == 54               # 53.72 steps
    assert P.feed_steps(5, 720, 8070, 107) == 89               # 89.53: cut, where round() gives 90
    assert P.feed_steps(112, 720, 8070, 107) == 1916 + 89      # a regular feed and the rest


def test_regular_feed():
    assert [P.regular_feed(pitch) for pitch in (3, 4, 6, 8)] == [107, 107, 107, 103]
    assert P.regular_feed(4, feather_depth=50) == 119


def pass_command(number, size, direction=0):
    p = bytearray(P.CMD_PAYLOAD)
    struct.pack_into("<HH", p, 0, P.OP_PASS, P.CONST)
    struct.pack_into("<I", p, 8, size)
    struct.pack_into("<H", p, 28, number)
    p[56] = direction
    return bytes(p)


def small_job():
    data = bytes(range(256)) * 80        # 20480 bytes -> 3 packets
    return Job(setup=[P.query_payload(0x45)],
               prepare=struct.pack("<HH", P.OP_PREPARE, P.CONST),
               start=struct.pack("<HH", P.OP_START, P.CONST),
               passes=[(pass_command(1, 0), b""), (pass_command(2, len(data)), data)],
               end=struct.pack("<HH", P.OP_END, P.CONST), source="test")


def test_jobfile_roundtrip(tmp_path):
    job = small_job()
    job.save(tmp_path / "j.xhg")
    back = Job.load(tmp_path / "j.xhg")
    assert back.passes == job.passes and back.setup == job.setup
    assert (back.prepare, back.start, back.end, back.source) == (job.prepare, job.start, job.end, "test")


def reply(op, ok=1, f4=0, state=2, received=0, done=0):
    payload = struct.pack("<6H", op, ok, f4, state, received, done)
    raw = bytearray(P.command(0x300, payload))
    return bytes(raw)


class FakeBoard:
    """Answers like the recorded board: empty replies while busy, 'buffer full' once."""

    def __init__(self):
        self.writes = []
        self.queue = []
        self.full_once = True
        self.busy_once = True

    def write(self, data):
        self.writes.append(data)
        if not data.startswith(P.MAGIC + P.TAG_CMD):
            return
        op, = struct.unpack_from("<H", data, 32)
        if op == P.OP_QUERY:
            sub = data[38]
            if self.busy_once:          # first an empty reply, then "ask again"
                self.busy_once = False
                self.queue += [reply(0, 0), reply(sub, 2)]
            else:
                self.queue.append(reply(sub))
        elif op == P.OP_PREPARE:
            self.queue += [reply(0, 0)] * 3 + [reply(P.OP_PREPARE)]
        elif op == P.OP_START:
            self.queue.append(reply(P.OP_START))
        elif op == P.OP_PASS:
            n = struct.unpack_from("<H", data, 60)[0]
            if n == 2 and self.full_once:
                self.full_once = False
                self.queue.append(reply(P.OP_PASS, ok=0, state=6, received=2, done=1))
            else:
                self.queue.append(reply(P.OP_PASS, state=0x0D, received=n, done=n))
        elif op == P.OP_END:
            self.queue.append(reply(P.OP_END))

    def read(self):
        return self.queue.pop(0)


def test_sender_flow():
    board = FakeBoard()
    Sender(board, sleep=lambda s: None).run(small_job())
    ops = [(struct.unpack_from("<H", w, 32)[0], struct.unpack_from("<I", w, 18)[0])
           for w in board.writes if w.startswith(P.MAGIC + P.TAG_CMD)]
    # query asked twice (busy answer), pass 2 sent twice (buffer full)
    assert [o for o, _ in ops] == [1, 1, 2, 3, 4, 4, 4, 9]
    seqs = [s for _, s in ops]
    assert seqs[0] == 1 and seqs == sorted(seqs)
    data_writes = [w for w in board.writes if w.startswith(P.MAGIC + P.TAG_DATA)]
    assert len(data_writes) == 2            # one transfer per attempt
    assert not board.queue


def test_sender_takes_passes_as_they_are_made():
    job = small_job()
    job.passes = (p for p in job.passes)        # a stream: the number of passes is not known
    seen = []
    Sender(FakeBoard(), sleep=lambda s: None).run(job, progress=lambda i, n: seen.append((i, n)))
    assert seen == [(1, None), (2, None)]


class Answers:
    """Answers every command with the next canned reply."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.writes = 0

    def write(self, data):
        self.writes += 1

    def read(self):
        return self.replies.pop(0)


class Ticks:
    """A clock that moves 10 s further every time it is read."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 10.0
        return self.now


HELLO = P.query_payload(0x30, bytes.fromhex("01001100"))


def test_refused_query_raises_by_default():
    # seen live on 2026-12-07: right after a job the board refused the hello (ok 0, state 0x0d)
    board = Answers(reply(0x30, ok=0, f4=1, state=0x0D))
    with pytest.raises(P.Refused) as e:
        Sender(board, sleep=lambda s: None).query(HELLO)
    assert isinstance(e.value, P.ProtocolError) and e.value.reply.ok == 0


def test_query_can_wait_while_the_board_is_busy():
    board = Answers(reply(0x30, ok=0, f4=1, state=0x0D), reply(0x30, ok=0, f4=1, state=0x0D),
                    reply(0x30, state=0x0D))
    waits = []
    r = Sender(board, sleep=lambda s: None).query(HELLO, wait_busy=waits.append)
    assert r.ok == 1 and board.writes == 3
    assert len(waits) == 2 and waits[0].state == 0x0D


def test_busy_wait_gives_up_after_the_timeout():
    board = Answers(*[reply(0x30, ok=0, f4=1, state=0x0D)] * 20)
    with pytest.raises(TimeoutError):
        Sender(board, sleep=lambda s: None, clock=Ticks()).query(HELLO, timeout=60,
                                                                 wait_busy=lambda r: None)


@pytest.mark.skipif(not os.environ.get("XHG_CAPTURE"), reason="set XHG_CAPTURE to a capture file")
def test_rebuild_recorded_capture():
    tool = os.path.join(os.path.dirname(HERE), "xhgprint")
    r = subprocess.run([sys.executable, tool, "verify", os.environ["XHG_CAPTURE"]],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def answer(events, sub):
    """The board's accepted answer to query `sub` among the recorded events of a job."""
    asked = False
    for kind, data in events:
        if kind == "W":
            asked = data.startswith(P.MAGIC + P.TAG_CMD) and data[32] == P.OP_QUERY and data[38] == sub
        elif asked and len(data) == P.CMD_SIZE:
            r = P.Reply(data)
            if r.op == sub and r.ok == 1:
                return r.payload
    raise AssertionError(f"no answer to query {sub:#x}")


@pytest.mark.skipif(not os.environ.get("XHG_CAPTURE"), reason="set XHG_CAPTURE to a capture file")
def test_recorded_feed_steps_follow_the_boards_coefficient():
    from xhg import capture
    checked = 0
    for cj in capture.jobs(os.environ["XHG_CAPTURE"], keep_events=True):
        ydpi = S.job_ydpi(next(q for q in cj.setup if q[6] == 0x35))
        if ydpi not in P.JOB_COEFFICIENT:
            continue                         # not MainTop's: the calibration tool's jobs are at 180 dpi
        coefficient = S.board_coefficient(answer(cj.events, 0x35))
        for n in cj.order:
            feed, steps = struct.unpack_from("<II", cj.commands[n], 32)
            assert P.feed_steps(feed, ydpi, coefficient, P.regular_feed(ydpi // 180)) == steps, \
                (f"{cj.when:%H:%M:%S}", ydpi, coefficient, n, feed, steps)
        checked += 1
    if not checked:
        pytest.skip("no MainTop job in this capture")


from xhg import sender as S                  # noqa: E402
from xhg.convert import pass_command as real_pass_command   # noqa: E402


class OriginBoard(FakeBoard):
    """FakeBoard whose answer to 0x35 reports PRT ORIGIN and the COEFFICIENT."""

    def __init__(self, origin, coefficient=0):
        super().__init__()
        self.origin = origin
        self.coefficient = coefficient
        self.busy_once = False

    def write(self, data):
        if data.startswith(P.MAGIC + P.TAG_CMD) and struct.unpack_from("<H", data, 32)[0] == P.OP_QUERY \
                and data[38] == 0x35:
            self.writes.append(data)
            payload = bytearray(struct.pack("<6H", 0x35, 1, 0, 2, 0, 0).ljust(30, b"\0"))
            struct.pack_into("<H", payload, 8, self.coefficient)
            struct.pack_into("<H", payload, 22, self.origin)
            self.queue.append(P.command(0x300, bytes(payload)))
            return
        super().write(data)


def origin_job():
    data = bytes(range(256)) * 80
    return Job(setup=[P.query_payload(0x45), P.query_payload(0x35)],
               prepare=struct.pack("<HH", P.OP_PREPARE, P.CONST),
               start=struct.pack("<HH", P.OP_START, P.CONST),
               passes=[(real_pass_command(1, 0, 107, 417, 417, 417, 0), b""),
                       (real_pass_command(2, len(data), 107, 417, 1265, 422, 0), data)],
               end=struct.pack("<HH", P.OP_END, P.CONST), source="test")


def pass_positions(board):
    return [struct.unpack_from("<3H", w, 32 + 46) for w in board.writes
            if w.startswith(P.MAGIC + P.TAG_CMD) and struct.unpack_from("<H", w, 32)[0] == P.OP_PASS]


def test_passes_move_with_the_boards_origin():
    same, moved = OriginBoard(S.JOB_ORIGIN), OriginBoard(S.JOB_ORIGIN + 71)
    Sender(same, sleep=lambda s: None).run(origin_job())
    Sender(moved, sleep=lambda s: None).run(origin_job())
    assert pass_positions(same)[-1] == (417, 1265, 422)
    assert pass_positions(moved)[-1] == (488, 1336, 493)
    assert len(pass_positions(moved)) == len(pass_positions(same))


def test_no_origin_in_the_answer_moves_nothing():
    assert S.board_origin(bytes(20)) is None
    assert S.board_origin(bytes(30)) is None                    # 0 is not an origin
    command = bytes(46) + struct.pack("<3H", 417, 1265, 422) + bytes(10)
    assert S.shift_pass(command, 0) == command
    assert struct.unpack_from("<3H", S.shift_pass(command, -7), 46) == (410, 1258, 415)
    board = OriginBoard(0)
    Sender(board, sleep=lambda s: None).run(origin_job())
    assert pass_positions(board)[-1] == (417, 1265, 422)


def feed_job(ydpi, feeds):
    """A job at ydpi whose passes have these (feed, motor steps): a skipping pass, then data passes."""
    data = bytes(range(256)) * 80
    passes = []
    for n, (feed, steps) in enumerate(feeds, 1):
        size = len(data) if n > 1 else 0
        start, ink_end, next_start = (417, 1265, 422) if size else (0, 0, 0)
        command = bytearray(real_pass_command(n, size, feed, start, ink_end, next_start, 0))
        struct.pack_into("<I", command, 36, steps)
        passes.append((bytes(command), data if size else b""))
    query = P.query_payload(0x35, struct.pack("<IIHHH", 96, 400, 360, ydpi, 360))
    return Job(setup=[P.query_payload(0x45), query],
               prepare=struct.pack("<HH", P.OP_PREPARE, P.CONST),
               start=struct.pack("<HH", P.OP_START, P.CONST),
               passes=passes, end=struct.pack("<HH", P.OP_END, P.CONST), source="test")


def sent_passes(board):
    """{pass number: OP_PASS payload} as the board got them."""
    return {struct.unpack_from("<H", w, 60)[0]: w[32:126] for w in board.writes
            if w.startswith(P.MAGIC + P.TAG_CMD) and struct.unpack_from("<H", w, 32)[0] == P.OP_PASS}


def sent_steps(board):
    return [struct.unpack_from("<II", c, 32) for _, c in sorted(sent_passes(board).items())]


def test_feed_steps_follow_the_boards_coefficient():
    # jobs made here assume COEFFICIENT 8070 at 720 dpi; with 7000 a step moves the paper less
    feeds = [(428, 4 * 1916), (107, 1916), (107, 1916)]
    same, other = OriginBoard(S.JOB_ORIGIN, 8070), OriginBoard(S.JOB_ORIGIN + 71, 7000)
    Sender(same, sleep=lambda s: None).run(feed_job(720, feeds))
    Sender(other, sleep=lambda s: None).run(feed_job(720, feeds))
    assert sent_steps(same) == feeds
    assert sent_steps(other) == [(428, 4 * 2209), (107, 2209), (107, 2209)]
    assert pass_positions(other)[-1] == (488, 1336, 493)             # PRT ORIGIN still applies
    for n, command in sent_passes(other).items():                    # nothing else changes
        want = S.shift_pass(feed_job(720, feeds).passes[n - 1][0], 71)
        assert command[:36] + command[40:] == want[:36] + want[40:]


def test_feed_steps_stay_when_the_board_agrees_or_the_job_is_not_ours():
    cases = [(540, 5645, [(535, 18260), (107, 3652), (107, 3652)]),   # MainTop's 360 x 540 job of 06/12
             (1080, 8070, [(214, 2554), (107, 1277), (107, 1277)]),
             (180, 5642, [(179, 0), (179, 6966)])]                     # the calibration tool's jobs
    for ydpi, coefficient, feeds in cases:
        board = OriginBoard(S.JOB_ORIGIN, coefficient)
        Sender(board, sleep=lambda s: None).run(feed_job(ydpi, feeds))
        assert sent_steps(board) == feeds, ydpi


def test_no_coefficient_or_resolution_keeps_the_steps():
    assert S.board_coefficient(bytes(8)) is None
    assert S.board_coefficient(bytes(30)) is None                     # 0 is not a coefficient
    assert S.board_coefficient(struct.pack("<6H", 0x35, 1, 0, 2, 7000, 0)) == 7000
    assert S.job_ydpi(P.query_payload(0x35)) is None
    assert S.job_ydpi(feed_job(1080, []).setup[1]) == 1080
    for board in (OriginBoard(S.JOB_ORIGIN), OriginBoard(S.JOB_ORIGIN, 7000)):
        Sender(board, sleep=lambda s: None).run(origin_job())          # its 0x35 query has no resolution
        assert sent_steps(board) == [(107, 1916), (107, 1916)]
