"""ENTTEC Open DMX USB (an FTDI chip without a processor): the engine makes the DMX signal itself, through FTDI's
D2XX driver when it is there, else the serial port with RTS off; a USB interface that doesn't answer the Pro
protocol plays as one."""

import sys
import time
import types

import pytest

from amadeus.dmx import devices, outputs


class FakeSerial:
    opened: list = []

    def __init__(self):
        self.events: list = []
        self._break = False
        self.rts = self.dtr = True  # pyserial's defaults
        self.port = None

    def open(self):
        self.at_open = {"rts": self.rts, "dtr": self.dtr}
        FakeSerial.opened.append(self)

    @property
    def break_condition(self):
        return self._break

    @break_condition.setter
    def break_condition(self, on):
        self._break = on
        self.events.append(("break", on))

    def write(self, data):
        self.events.append(("data", bytes(data)))

    def close(self):
        self.events.append(("closed",))


class FakeFTDI:
    """An FTDI device through D2XX (ftd2xx's FTD2XX)."""

    SETUP = ("resetDevice", "setBaudRate", "setDataCharacteristics", "setFlowControl", "clrRts", "purge")

    def __init__(self, how):
        self.how, self.calls, self.events = how, [], []

    def __getattr__(self, name):
        if name in self.SETUP:
            return lambda *a: self.calls.append((name, a))
        raise AttributeError(name)

    def setBreakOn(self):
        self.events.append(("break", True))

    def setBreakOff(self):
        self.events.append(("break", False))

    def write(self, data):
        self.events.append(("data", bytes(data)))

    def close(self):
        self.events.append(("closed",))


def _ftd2xx(monkeypatch, serials):
    opened = []

    def open_(i=0, update=True):
        opened.append(FakeFTDI(("index", i)))
        return opened[-1]

    def open_ex(serial, flags=1, update=True):
        opened.append(FakeFTDI(("serial", serial)))
        return opened[-1]

    mod = types.SimpleNamespace(listDevices=lambda flags=0: list(serials), open=open_, openEx=open_ex)
    monkeypatch.setitem(sys.modules, "ftd2xx", mod)
    return opened


@pytest.fixture
def fake_serial(monkeypatch):
    FakeSerial.opened = []
    monkeypatch.setitem(sys.modules, "serial", types.SimpleNamespace(Serial=FakeSerial))
    monkeypatch.setitem(sys.modules, "ftd2xx", None)  # no D2XX driver: import fails, the serial port is used
    return FakeSerial


def _ports(monkeypatch, ports, answers=None):
    monkeypatch.setattr(outputs, "usb_ports", lambda: ports)
    monkeypatch.setattr(outputs, "probe", lambda port, timeout=0.4: (answers or {}).get(port, {}))


def _frames(events):
    return [e[1] for e in events if e[0] == "data"]


def _until(ok, timeout=3.0):
    """Wait for the output's thread to have written what `ok` looks for: on a busy CI runner it gets the CPU late."""
    end = time.monotonic() + timeout
    while not ok() and time.monotonic() < end:
        time.sleep(0.01)
    return ok()


def test_open_dmx_over_serial_streams_break_then_frames_rts_off(fake_serial):
    out = outputs.EnttecOpenOutput("COM3", universe=2, owner=True)
    try:
        s = fake_serial.opened[0]
        assert out.via == "serial"
        assert (s.port, s.baudrate, s.stopbits, s.bytesize, s.parity) == ("COM3", 250000, 2, 8, "N")
        assert s.at_open == {"rts": False, "dtr": False}  # RTS on keeps an Open DMX silent
        out.send({2: bytes([255, 128]) + bytes(510), 1: bytes([7] * 512)})
        assert _until(lambda: _frames(s.events) and _frames(s.events)[-1][:3] == bytes([0, 255, 128]))
        frames = _frames(s.events)
        assert frames and len(frames[-1]) == 513
        assert frames[-1][:3] == bytes([0, 255, 128])  # start code 0, then the set's universe 2
        first = s.events.index(("data", frames[0]))
        assert s.events[first - 2 : first] == [("break", True), ("break", False)]
        out.blackout([2])
        assert _until(lambda: _frames(s.events)[-1] == bytes(513))
    finally:
        out.close()
    assert s.events[-1] == ("closed",)
    assert not out._thread.is_alive()


def test_open_dmx_steady_25_frames_a_second(fake_serial):
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    start = time.perf_counter()
    try:
        time.sleep(0.5)
    finally:
        out.close()
    took = time.perf_counter() - start
    n = len(_frames(fake_serial.opened[0].events))
    assert n <= took * 25 + 3  # 25/s, not as fast as it can
    assert n >= 3  # a stream, not one frame (a busy CI runner gives the thread the CPU late, so not a full 12)


def test_a_late_thread_never_cuts_the_frame_on_the_wire(monkeypatch):
    """A busy computer: the thread gets its turn late, past the next frame's time. The next break still waits until
    the last frame is out (22.6 ms), or the fixture reads half a frame and flickers."""
    breaks, writes = [], []

    class SlowChip:
        def brk(self, on):
            if on:
                breaks.append(time.perf_counter())
            time.sleep(0.03)  # late every time: a frame takes longer than its 40 ms

        def write(self, frame):
            writes.append(time.perf_counter())

        def close(self):
            pass

    monkeypatch.setattr(outputs, "_open_d2xx", lambda port: SlowChip())
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    try:
        assert _until(lambda: len(breaks) > 4)
    finally:
        out.close()
    assert all(b - w >= 0.0226 for w, b in zip(writes, breaks[1:], strict=False))


def test_open_dmx_through_d2xx_matches_the_ports_serial(monkeypatch, fake_serial):
    opened = _ftd2xx(monkeypatch, [b"FT000001", b"A6008ISP"])
    monkeypatch.setattr(outputs, "_port_serial", lambda port: "A6008ISPA")  # Windows adds the channel letter
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    try:
        dev = opened[0]
        assert out.via == "D2XX" and not fake_serial.opened
        assert dev.how == ("serial", b"A6008ISP")
        assert [c[0] for c in dev.calls] == list(FakeFTDI.SETUP)
        assert ("setBaudRate", (250000,)) in dev.calls and ("setDataCharacteristics", (8, 2, 0)) in dev.calls
        out.send({1: bytes([9]) + bytes(511)})
        assert _until(lambda: _frames(dev.events) and _frames(dev.events)[-1][:2] == bytes([0, 9]))
        frames = _frames(dev.events)
        assert frames[-1][:2] == bytes([0, 9])
        first = dev.events.index(("data", frames[0]))
        assert dev.events[first - 2 : first] == [("break", True), ("break", False)]
    finally:
        out.close()
    assert dev.events[-1] == ("closed",)


def test_the_only_ftdi_device_is_used_whatever_its_port_says(monkeypatch, fake_serial):
    opened = _ftd2xx(monkeypatch, [b"XYZ"])
    monkeypatch.setattr(outputs, "_port_serial", lambda port: None)
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    out.close()
    assert out.via == "D2XX" and opened[0].how == ("index", 0)


def test_several_ftdi_devices_none_matching_falls_back_to_the_port(monkeypatch, fake_serial):
    opened = _ftd2xx(monkeypatch, [b"AAA", b"BBB"])
    monkeypatch.setattr(outputs, "_port_serial", lambda port: "CCC")
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    out.close()
    assert out.via == "serial" and not opened and fake_serial.opened[0].port == "COM3"


def test_a_d2xx_device_that_refuses_falls_back_to_the_port(monkeypatch, fake_serial):
    opened = _ftd2xx(monkeypatch, [b"AAA"])

    def refuse(self, *a):
        raise OSError("FT_DEVICE_NOT_OPENED")

    monkeypatch.setattr(FakeFTDI, "resetDevice", refuse, raising=False)
    out = outputs.EnttecOpenOutput("COM3", owner=True)
    out.close()
    assert out.via == "serial" and opened[0].events == [("closed",)]


def test_ftdi_that_does_not_answer_plays_as_open_dmx(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM3", "vid": 0x0403, "pro": False}])
    out = outputs.open_output({"output": {"type": "enttec_pro", "port": "COM3"}}, owner=True)
    try:
        assert isinstance(out, outputs.EnttecOpenOutput)
    finally:
        out.close()


def test_a_busy_widget_answering_the_second_time_is_a_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM3", "vid": 0x0403, "pro": False}], answers={"COM3": {"pro": True}})
    assert outputs.usb_protocol("COM3") == ("COM3", "pro")


def test_widget_that_answers_is_a_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM4", "vid": 0x0403, "pro": True}])
    assert outputs.usb_protocol("auto") == ("COM4", "pro")


def test_non_ftdi_usb_port_stays_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "/dev/cu.usbmodem1", "vid": 0x16C0, "pro": False}])
    assert outputs.usb_protocol("/dev/cu.usbmodem1") == ("/dev/cu.usbmodem1", "pro")


def test_same_serial_with_the_channel_letter():
    assert outputs._same_serial(b"A6008isP", "A6008ISPA")
    assert outputs._same_serial(b"A6008ISP", "a6008isp")
    assert not outputs._same_serial(b"", "A")
    assert not outputs._same_serial(b"AAA", "BBB")


def test_device_protocol_and_type_skip_the_asking(monkeypatch, fake_serial):
    monkeypatch.setattr(outputs, "usb_ports", lambda: pytest.fail("asked the ports"))
    devs = [
        {"id": "usb", "name": "Open DMX", "type": "enttec_pro", "port": "COM3", "protocol": "open"},
        {"id": "usb2", "name": "Open DMX 2", "type": "enttec_open", "port": "COM5"},
    ]
    assert devices.validate(devs) == []
    rig = {"dmx": {"1": {"device": "usb"}, "2": {"device": "usb2"}}}
    assert devices.check_mapping(rig, devs) == []
    specs = devices.resolve(rig, devs)
    outs = [outputs.usb_output(s, owner=True) for s in specs]
    try:
        assert all(isinstance(o, outputs.EnttecOpenOutput) for o in outs)
        assert [o.universe for o in outs] == [1, 2]
    finally:
        for o in outs:
            o.close()
