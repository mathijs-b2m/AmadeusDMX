"""ENTTEC Open DMX USB (an FTDI chip without a processor): the engine makes the DMX signal itself, and a USB
interface that doesn't answer the Pro protocol plays as one."""

import sys
import time
import types

import pytest

from amadeus.dmx import devices, outputs


class FakeSerial:
    opened: list = []

    def __init__(self, port, baud, **kw):
        self.port, self.baud, self.kw = port, baud, kw
        self.events: list = []
        self._break = False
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

    def flush(self):
        pass

    def close(self):
        self.events.append(("closed",))


@pytest.fixture
def fake_serial(monkeypatch):
    FakeSerial.opened = []
    monkeypatch.setitem(sys.modules, "serial", types.SimpleNamespace(Serial=FakeSerial))
    return FakeSerial


def _ports(monkeypatch, ports, answers=None):
    monkeypatch.setattr(outputs, "usb_ports", lambda: ports)
    monkeypatch.setattr(outputs, "probe", lambda port, timeout=0.4: (answers or {}).get(port, {}))


def test_open_dmx_streams_break_then_frames(fake_serial):
    out = outputs.EnttecOpenOutput("COM3", universe=2, owner=True)
    try:
        s = fake_serial.opened[0]
        assert (s.baud, s.kw["stopbits"], s.kw["bytesize"], s.kw["parity"]) == (250000, 2, 8, "N")
        out.send({2: bytes([255, 128]) + bytes(510), 1: bytes([7] * 512)})
        time.sleep(0.15)
        frames = [e[1] for e in s.events if e[0] == "data"]
        assert frames and len(frames[-1]) == 513
        assert frames[-1][:3] == bytes([0, 255, 128])  # start code 0, then the set's universe 2
        # every frame follows a break: on, off, data
        first = s.events.index(("data", frames[0]))
        assert s.events[first - 2 : first] == [("break", True), ("break", False)]
        out.blackout([2])
        time.sleep(0.08)
        assert [e[1] for e in s.events if e[0] == "data"][-1] == bytes(513)
    finally:
        out.close()
    assert s.events[-1] == ("closed",)
    assert not out._thread.is_alive()


def test_ftdi_that_does_not_answer_plays_as_open_dmx(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM3", "vid": 0x0403, "pro": False}])
    out = outputs.open_output({"output": {"type": "enttec_pro", "port": "COM3"}}, owner=True)
    try:
        assert isinstance(out, outputs.EnttecOpenOutput)
    finally:
        out.close()


def test_widget_that_answers_plays_as_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM4", "vid": 0x0403, "pro": True}])
    out = outputs.open_output({"output": {"type": "enttec_pro", "port": "auto"}}, owner=True)
    assert isinstance(out, outputs.EnttecProOutput) and out.port == "COM4"


def test_a_busy_widget_answering_the_second_time_is_a_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "COM3", "vid": 0x0403, "pro": False}], answers={"COM3": {"pro": True}})
    assert outputs.usb_protocol("COM3") == ("COM3", "pro")


def test_non_ftdi_usb_port_stays_pro(monkeypatch, fake_serial):
    _ports(monkeypatch, [{"port": "/dev/cu.usbmodem1", "vid": 0x16C0, "pro": False}])
    assert outputs.usb_protocol("/dev/cu.usbmodem1") == ("/dev/cu.usbmodem1", "pro")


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
