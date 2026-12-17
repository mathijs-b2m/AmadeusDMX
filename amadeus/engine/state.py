"""What one fixture element does in one frame."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class State:
    dimmer: float = 0.0
    r: float = 0.0
    g: float = 0.0
    b: float = 0.0
    white: float = 0.0
    pan: float = 0.5  # DMX 0..1
    tilt: float = 0.5
    fx: str = "open"  # beam effect (moving heads): open, gobo, prism, frost, …
    gobo: int = 0  # which gobo, for the gobo effects
    fx_speed: float = 0.5  # rotation speed 0..1 for spinning effects
    fx_reverse: bool = False  # rotate the other way (mirrored heads)
    zoom: float = 0.0  # moving heads with a zoom: 0 = the tightest beam .. 1 = the widest
    size: float = 0.5  # lasers: shape size 0..1
    spin: float = 0.0  # lasers: rotation -1..1 (0 = still)
    lcolor: str = ""  # lasers: colour mode (base/accent/white/cycle: one colour; multi/rainbow: per beam)
    phase: float = -1.0  # lasers: ripple position across the fan 0..1 (-1: all beams lit)
    strobe_hz: float = 0.0  # strobing this fast (0: not): above strobe.CHANNEL_FROM_HZ a fixture with a strobe channel
    # flashes on it, its dimmer open at `dimmer` (library/strobe.py); a beat flash, slower, gates the dimmer. Everything
    # that dims or darkens a light works on `dimmer`, so it holds here
    gate: float = 1.0  # the flash on the beat grid: how much of `dimmer` is lit now. A light without a strobe channel
    # flashes with it on its dimmer, and the visualisers show it (`lit`); the show arc holds a head steady at gate 1
    dmx_pan: float | None = None  # pan/tilt sent as DMX (the target, slightly ahead); pan/tilt above is the
    dmx_tilt: float | None = None  # predicted real position, used by the visualiser
    laser: float = 0.0  # a party laser in an effect light (the mapper's "Laser" role): on (1) or off (0)
    layer: str = ""  # over the beam effect, from wheels of their own (fixtures.TEXTURES): "gobo2" (the second gobo
    # wheel's gobo, a texture), "gobo2_scroll" (that wheel turning), "animation" (an animation wheel turning in front),
    # "prism" or "prism_spin" over a gobo, or several ("animation+gobo2")
    layer_gobo: int = -1  # which gobo of the second wheel, which place of an animation wheel (-1: `gobo`'s number)
    layer_speed: float = -1.0  # how fast what is laid over turns (animation wheel, scroll, prism), 0..1 (-1: fx_speed)
    iris: float = 0.0  # moving heads with an iris: 0 = open .. 1 = as tight as the show closes it

    @property
    def lit(self) -> float:
        """The level this frame, with the flash: what a dimmer plays and the visualisers show."""
        return self.dimmer * self.gate

    def blend(self, o: State, k: float) -> State:
        out = State(*(getattr(self, f) * (1 - k) + getattr(o, f) * k for f in NUMERIC))
        src = o if k >= 0.5 else self  # discrete: switch halfway
        out.fx, out.gobo, out.fx_speed, out.fx_reverse = src.fx, src.gobo, src.fx_speed, src.fx_reverse
        out.size, out.spin, out.lcolor, out.phase = src.size, src.spin, src.lcolor, src.phase
        out.dmx_pan, out.dmx_tilt, out.strobe_hz, out.gate = src.dmx_pan, src.dmx_tilt, src.strobe_hz, src.gate
        out.laser, out.layer, out.layer_gobo, out.layer_speed = src.laser, src.layer, src.layer_gobo, src.layer_speed
        out.iris = self.iris * (1 - k) + o.iris * k
        # two shows' motors: the head travels from one target to the other, but only when both aim on the same turn.
        # The same aim can sit a whole pan turn away, or with the tilt flipped over; sliding the DMX between those
        # sweeps the beam round the back of the room, so those switch halfway and the motor takes its one move
        targets = (self.dmx_pan, o.dmx_pan, self.dmx_tilt, o.dmx_tilt)
        if (
            None not in targets
            and abs(self.dmx_pan - o.dmx_pan) <= BLEND_PAN_MAX
            and abs(self.dmx_tilt - o.dmx_tilt) <= BLEND_TILT_MAX
        ):
            out.dmx_pan = self.dmx_pan * (1 - k) + o.dmx_pan * k
            out.dmx_tilt = self.dmx_tilt * (1 - k) + o.dmx_tilt * k
        if abs(self.pan - o.pan) > BLEND_PAN_MAX or abs(self.tilt - o.tilt) > BLEND_TILT_MAX:  # (the visualiser's too)
            out.pan, out.tilt = src.pan, src.tilt
        out.zoom = self.zoom * (1 - k) + o.zoom * k
        return out


NUMERIC = ("dimmer", "r", "g", "b", "white", "pan", "tilt")
BLEND_PAN_MAX = 0.2  # DMX: two targets further apart than this are on another turn (a 540° head: 108°), not slid
BLEND_TILT_MAX = 0.3
