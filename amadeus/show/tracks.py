"""A light show per track: analysis and plan built in the background the first time a track appears."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from amadeus import aikey
from amadeus.director.cinematic import NAME as CINEMATIC
from amadeus.director.style import SetGenre
from amadeus.director.timecode import NAME as SHOW_PIECE
from amadeus.engine import Engine
from amadeus.show.jobs import PLAN, SHOW, STEMS, Jobs

MOVES = ("calm", "moderate", "as directed")
WRITING_S = 1.0  # a show takes longer than this to write: its deck and the log say so
SLOW_S = 60.0  # a show still being written after this long: the log says what may help
RETRY_S = 30.0  # a track that couldn't be prepared is tried again this much later (not for every packet)


class GiveWay(Exception):
    """This track's separation stops for one that matters more now."""


class TrackShows:
    """Analysis + plan + engine per track, built in the background the first time a track appears."""

    def __init__(self, rig: dict, director: str, cache: Path, real_output: bool = False, helpers=None):
        """`helpers` (show/helper.py): processes for the heavy work, beside a running light loop; None: done here."""
        self.rig, self.director, self.cache = rig, director, cache
        self.real_output = real_output
        self.helpers = helpers
        self.shows: dict[str, tuple] = {}  # file → (analysis, plan, engine, director used)
        self.pending: set[str] = set()
        self.reshaping: set[str] = set()  # tracks being planned again for a new shape (the night card says so)
        self.failed: dict[str, float] = {}  # file → when preparing it last failed
        self.stood_in: dict[str, float] = {}  # file → when the rules last stood in for the model (asked again later)
        self.status: dict[str, dict] = {}  # file → progress per step, for the visualiser
        self.pool = Jobs()  # (the playing track first)
        self.lock = threading.Lock()
        self.set_genre = SetGenre()  # the set's genre: tracks of a genre share a house style
        self.shape = (2, 1, True, False, 2)  # the show arc's shape for the plans (show/arc.py, plan_shape)
        self.directed: dict[str, list] = {}  # file → the director's plan, before calming
        self.lightshow = False  # the operator's timecode show: every track written as one
        self.named = ""  # the DJ's named show (director/style.py, NAMED): every track lit in it
        from amadeus.show import looklog
        from amadeus.show.repertoire import Repertoire

        self.repertoire = Repertoire(lambda since: looklog.read(since=since))  # tonight's head movements

    def _style_genre(self, file: str):
        if self.named:
            return self.named
        return lambda a: self.set_genre.genre_for(file, a.genre, a.genre_source)

    def wanted(self) -> str:
        """The director the tracks are planned by: the timecode show's while it is on, else the decision model."""
        return SHOW_PIECE if self.lightshow else self.director

    def set_director(self, director: str):
        """Switch decision model: every known track gets a plan from the new one (cached plans are instant)."""
        if director == self.director:
            return
        print(f"  ⇄ decision model: {self.director} → {director}")
        self.director = director
        if director != "openai":
            aikey.not_needed()
        self._replan()

    def set_lightshow(self, on: bool):
        """The operator's timecode show on or off (the wire still calls it the lightshow): every known track is
        planned and written again (the old show keeps playing until the new one is ready)."""
        if on == self.lightshow:
            return
        print(f"  ⇄ timecode show {'on: every track written as one' if on else 'off'}", flush=True)
        self.lightshow = on
        self._replan()

    def set_named(self, key: str):
        """The DJ's named show (a key of style.NAMED, "": none): every known track is planned again in it (the
        old show keeps playing until the new one is ready)."""
        if key == self.named:
            return
        print(f"  ⇄ named show: {key or 'off'}", flush=True)
        self.named = key
        self._replan()

    def _in_style(self, a) -> bool:
        """Is this analysis' plan lit in the named show as it is now (or in no named show, when none is on)?"""
        from amadeus.director.style import NAMED

        if self.lightshow or _programmed(a):  # a program of its own: no style at all
            return True
        style = getattr(a, "style", "")
        return style == self.named if self.named else style not in NAMED

    def _replan(self):
        with self.lock:  # busy tracks pick up the change themselves (their job notices and restarts)
            files = [f for f in self.shows if f not in self.pending]
            for f in files:
                self.pending.add(f)
        for f in files:
            self.pool.submit(self._build, f, False)

    def set_shape(self, shape: tuple):
        """The show arc's shape changed (head movement, look changes): every track's engine is built again from
        its reshaped plan, in the background (the old one keeps playing until the new one is ready)."""
        if shape == self.shape:
            return
        ambient = ", warm-up ambience" if len(shape) > 3 and shape[3] else ""
        level = f", intensity level {shape[4]}" if len(shape) > 4 else ""
        level += "".join(f", {k} {v}" for k, v in (shape[5] if len(shape) > 5 else ()) if v != "auto")
        print(f"  ⇄ plans: heads {MOVES[shape[0]]}, a look held {shape[1]} phrase(s){ambient}{level}", flush=True)
        self.shape = level = shape
        with self.lock:
            files = [f for f in self.shows if f in self.directed]
        for f in files:
            with self.lock:
                self.reshaping.add(f)
            self.pool.submit(self._recalm, f, level)

    def replanning(self) -> bool:
        """Is a track being planned again for the arc's new shape (a level, a knob, a preference)?"""
        with self.lock:
            return bool(self.reshaping)

    def _recalm(self, file: str, level: tuple):
        from amadeus.show.arc import shape_plan

        try:
            with self.lock:
                show, plan = self.shows.get(file), self.directed.get(file)
            if show is None or plan is None or level != self.shape:
                return
            played = shape_plan(self._tonight(file, show[0], plan, show[3]), level)
            engine = self._engine(file, show[0], played, show[3])
            with self.lock:  # only if nothing newer came meanwhile (the AI's plan, another level)
                if self.directed.get(file) is plan and self.shape == level:
                    self.shows[file] = (show[0], played, engine, show[3])
                    print(
                        f"  ✓ {Path(file).name}: reshaped (heads {MOVES[level[0]]}, looks held {level[1]})", flush=True
                    )
        except BaseException as e:  # noqa: BLE001 - a bad track must never stop the show
            print(f"  ⚠ could not calm {Path(file).name}: {e}")
        finally:
            with self.lock:
                if level == self.shape:  # (a newer shape's plans are still on their way)
                    self.reshaping.discard(file)

    def get(self, file: str):
        with self.lock:
            show = self.shows.get(file)
            failed_recently = time.monotonic() - self.failed.get(file, -RETRY_S) < RETRY_S
            if show is None and file not in self.pending and not failed_recently:
                self.pending.add(file)
                self.pool.add(SHOW, self._build, file)
            elif show is not None and file not in self.pending and self._ask_again(file):
                self.pending.add(file)  # the model didn't answer for this track: once more (credit added, say)
                self.pool.submit(self._build, file, False)
        return show

    def retrain(self, file: str) -> bool:
        """The song was trained on the pads or its feel dialled: its show is written again from the same plan, in
        the background (the old one keeps playing until the new one is ready, then fades over)."""
        with self.lock:
            show = self.shows.get(file)
            if show is None or file in self.pending:  # (a build on its way reads the training itself)
                return False
            self.pending.add(file)
        self.pool.submit(self._retrain, file)
        return True

    def _retrain(self, file: str):
        try:
            with self.lock:
                show = self.shows.get(file)
            if show is None:
                return
            engine = self._engine(file, show[0], show[1], show[3])
            with self.lock:
                if self.shows.get(file) is show:
                    self.shows[file] = (show[0], show[1], engine, show[3])
            print(f"  ✓ {Path(file).name}: written again (pads, feel)", flush=True)
        except BaseException as e:  # noqa: BLE001 - a bad track must never stop the show
            print(f"  ⚠ could not write {Path(file).name} again: {e}")
        finally:
            with self.lock:
                self.pending.discard(file)

    def _ask_again(self, file: str) -> bool:
        since = self.stood_in.get(file)
        return since is not None and time.monotonic() - since >= aikey.RETRY_S and aikey.may_ask()

    def progress(self, file: str) -> dict:
        """What is ready for a track: analysis, instruments, AI plan, and which plan the lights use."""
        st = dict(self.status.get(file, {}))
        show = self.shows.get(file)
        st["lights"] = show[3] if show else None
        if not st.get("writing"):  # (said only while its show is being written)
            st.pop("writing", None)
        if "since" in st:
            st["elapsed"] = round(time.monotonic() - st.pop("since"))
        return st

    def _step(self, file: str, **kw):
        st = self.status.setdefault(file, {})
        if kw.get("stems") == "running" or kw.get("ai") == "running":
            st["since"] = time.monotonic()
        st.update(kw)

    def _build(self, file: str, first: bool = True):
        """A track's show, in steps, so that a playing track's come before another's (jobs.py): the rules' show (at
        once), the separated instruments, the chosen director's plan. Not `first`: planned again, the last step only."""
        if first:
            self._step_of(file, self._first_show)
        else:
            self._step_of(file, self._direct, None)

    def _step_of(self, file: str, fn, *args):
        """One step of preparing a track; it returns the next: (which, function, its arguments), or None when done."""
        then = None
        try:
            if not Path(file).exists():
                print(f"  ⚠ {file} not found on disk")
                return
            then = fn(file, *args)
            if then is not None:
                step, fn, *args = then
                self.pool.add(step, self._step_of, file, fn, *args)
        except BaseException as e:  # noqa: BLE001 - a bad track must never stop the show
            self.failed[file] = time.monotonic()  # not again for every packet: in RETRY_S, if it's still on a deck
            for step, state in list(self.status.get(file, {}).items()):
                if state == "running":  # (the deck's icons: not at work for ever)
                    self._step(file, **{step: "failed"})
            again = "the show it has plays on" if file in self.shows else f"trying again in {RETRY_S:.0f} s"
            print(f"  ⚠ could not prepare {Path(file).name}: {e} ({again})")
        finally:
            if then is None:  # (else still being prepared: the next step waits its turn)
                with self.lock:
                    self.pending.discard(file)

    def _quick(self, file: str) -> str:
        """The show that needs no model, installed; gives the director that planned it."""
        from amadeus.pipeline import get_plan

        quick = SHOW_PIECE if self.lightshow else "rules"  # (the timecode show needs no model either)
        heard = self.helpers.listen(file, self.lightshow) if self.helpers is not None else None
        a, plan = get_plan(Path(file), quick, False, rig=self.rig, style_genre=self._style_genre(file), analysis=heard)
        self._step(file, analysis="done")
        self._install(file, a, plan, _label(a, quick))
        return quick

    def _first_show(self, file: str) -> tuple:
        self._step(file, analysis="running")
        return STEMS, self._instruments, self._quick(file)

    def _instruments(self, file: str, done: str) -> tuple:
        try:
            if self._separate(file):  # the lights ran meanwhile; now the show gets the synth notes
                done = self._quick(file)
        except GiveWay:
            print(f"  ⧗ {Path(file).name}: separating it waits, a track on a deck goes first", flush=True)
            self._step(file, stems=None)
            return STEMS, self._instruments, done
        return PLAN, self._direct, done

    def _direct(self, file: str, done: str | None) -> None:
        """The chosen director's plan, when `done` (the plan installed last; None: planned again) isn't it already."""
        from amadeus.director import Cancelled
        from amadeus.pipeline import get_plan

        with self.lock:
            showing = self.shows.get(file)
        a = showing[0] if showing is not None else None
        restyled = a is not None and not self._in_style(a)
        if done is None and not self.lightshow and showing is not None and (showing[3] == SHOW_PIECE or restyled):
            # the timecode show switched off, or a named show on or off: the rules' show at once (a model's plan can
            # take minutes, or fail), then on to the model's
            a, plan = get_plan(Path(file), "rules", False, rig=self.rig, style_genre=self._style_genre(file))
            if not self.lightshow:
                self._install(file, a, plan, _label(a, "rules"))
                done = "rules"
        # (re)build until the plan of the CURRENT model, in the current named show, is installed
        while self.wanted() != done or (a is not None and not self._in_style(a)):
            director = self.wanted()
            # no key: the rules would stand in for the model, and their show is installed already
            no_key = director == "openai" and done == "rules" and aikey.missing()
            if director not in ("rules", SHOW_PIECE) and not _programmed(a) and not no_key:
                self._step(file, ai="running", ai_done=0, ai_total=0, ai_model=director)
            try:
                a, plan = get_plan(
                    Path(file),
                    director,
                    False,
                    cancel=lambda d=director, n=self.named: self.wanted() != d or self.named != n,
                    rig=self.rig,
                    style_genre=self._style_genre(file),
                    progress=lambda k, n, f=file: self.status[f].update(ai_done=k, ai_total=n),
                    saved_only=no_key,
                    analysis=a if done is not None else None,  # (just made: the step before this one)
                )
            except Cancelled:
                print(f"  ✗ {Path(file).name}: stopped {director} (decision model or named show switched)")
                continue
            if plan is None:  # nothing of the model's saved either: the rules' show is the show
                aikey.note_missing()
                self.stood_in.pop(file, None)
                self._step(file, ai="n/a")
            elif director == self.wanted() and _programmed(a) and director != SHOW_PIECE:
                # a cinematic track is lit by its own program, whichever model is chosen: the model is never
                # asked, so it didn't fail either (and its show is installed already, unless it is planned again)
                if done != "rules":
                    self._install(file, a, plan, _label(a, director))
                self.stood_in.pop(file, None)
                if director != "rules":
                    self._step(file, ai="n/a")
            elif director == self.wanted():
                model = director == "openai" or director.startswith("ollama")
                refused = model and aikey.stood_in(plan, director)
                self._install(file, a, plan, "rules" if refused else director)
                if refused and director == "openai" and aikey.missing():
                    self.stood_in.pop(file, None)  # no key: nothing to ask again, the rules' show is the show
                    self._step(file, ai="n/a")
                elif refused:
                    self.stood_in[file] = time.monotonic()
                    self._step(file, ai="failed")
                else:
                    self.stood_in.pop(file, None)
                    if director not in ("rules", SHOW_PIECE):
                        self._step(file, ai="done", ai_done=len(plan), ai_total=len(plan))
            done = director

    def _separate(self, file: str) -> bool:
        """Separate the instruments in a background process (own memory, the light loop isn't disturbed)
        before the AI plans the track. True if new notes became available."""
        from amadeus.audio import stems as stemlib
        from amadeus.audio.analysis import readable_audio

        if not stemlib.available():
            self._step(file, stems="n/a")
            return False
        src = readable_audio(Path(file), self.cache)
        if stemlib.load_notes(src) is not None:
            self._step(file, stems="done")
            return False
        self._step(file, stems="running")
        name = Path(file).name
        t0 = time.monotonic()
        other = stemlib.running(src)
        if other:  # already being separated (e.g. by an earlier session): wait for it
            print(f"  ⧗ {name}: instruments are already being separated (pid {other}), waiting …", flush=True)
            proc = None
            while stemlib.running(src):
                time.sleep(1.0)
                if self.pool.gives_way(STEMS, file):
                    raise GiveWay
        else:
            print(f"  ⧗ {name}: separating instruments in the background (the show already runs) …", flush=True)
            proc = stemlib.start_background(src, beside_show=True)
            while proc.poll() is None:
                time.sleep(1.0)
                if proc.poll() is None and self.pool.gives_way(STEMS, file):
                    stemlib.stop(proc, src)
                    raise GiveWay
        if stemlib.load_notes(src) is None:
            err = (
                (proc.stderr.read() or b"").decode(errors="replace").strip().splitlines()[-1:]
                if proc is not None and proc.stderr
                else []
            )
            print(f"  ⚠ {name}: separation failed ({err[0] if err else 'no output'}); continuing without it")
            self._step(file, stems="failed")
            return False
        print(f"  ✓ {name}: instruments separated in {time.monotonic() - t0:.0f} s")
        self._step(file, stems="done", stems_s=round(time.monotonic() - t0))
        return True

    def _level(self) -> int | None:
        return self.shape[4] if len(self.shape) > 4 else None

    def _engine(self, file: str, a, played, director: str):
        """The track's engine. A timecode show is written then (or loaded, when one written for this is saved):
        the deck's status says which step it is at, and whether it was written now or played from the store."""
        options = {"real_output": self.real_output, "fog_carry": True, "level": self._level()}
        name, t0 = Path(file).name, time.monotonic()

        def writing():
            self._step(file, writing=True)
            print(f"  ⧗ {name}: writing its show for this rig …", flush=True)

        def slow():
            print(
                f"  ⚠ {name}: still writing its show after {SLOW_S:.0f} s, the computer is busy (Perform Only, "
                "without the 3D stage, leaves it more room)",
                flush=True,
            )

        timers = [threading.Timer(WRITING_S, writing), threading.Timer(SLOW_S, slow)]
        for t in timers:
            t.daemon = True
            t.start()
        try:
            return self._engine_of(file, a, played, director, options)
        finally:
            for t in timers:
                t.cancel()
                t.join()  # (one just going off says so before the show is ready, not after)
            took = time.monotonic() - t0
            if took >= WRITING_S:
                print(f"  ⧗ {name}: written in {took:.1f} s", flush=True)
            self._step(file, writing=False)

    def _made(self, a, played, options: dict, step=None):
        """The engine, by a helper process when there is one."""
        engine = self.helpers.write(a, played, self.rig, options, step) if self.helpers is not None else None
        return Engine(a, played, self.rig, **options) if engine is None else engine

    def _engine_of(self, file: str, a, played, director: str, options: dict):
        if director != SHOW_PIECE:
            return self._made(a, played, options)
        from amadeus.engine import timecode as tc

        self._step(file, timecode="running", timecode_step=0, timecode_steps=tc.STEPS, timecode_text="")
        step = tc.progress.report = lambda k, text: self._step(file, timecode_step=k, timecode_text=text)
        try:
            engine = self._made(a, played, options, step)
        except BaseException:
            self._step(file, timecode="failed")
            raise
        finally:
            tc.progress.report = None
        self._step(file, timecode="done", timecode_from=getattr(engine, "tc_from", ""))
        return engine

    def _tonight(self, file: str, a, plan: list, director: str) -> list:
        """The plan with tonight's head movements (show/repertoire.py); a named show and the programs keep theirs."""
        if director == SHOW_PIECE and self.named:  # the timecode show writes its own cues, in the named show's colours
            import dataclasses

            from amadeus.director.style import named_palette

            return [dataclasses.replace(d, palette=named_palette(self.named, d.section, d.phrase) or d.palette)
                    for d in plan]  # fmt: skip
        if self.named or director == SHOW_PIECE or _programmed(a):
            return plan
        return self.repertoire.apply(file, getattr(a, "style", "") or getattr(a, "genre", ""), plan, director)

    def _install(self, file, a, plan, director):
        from amadeus.show.arc import shape_plan

        level = self.shape
        played = shape_plan(self._tonight(file, a, plan, director), level)
        engine = self._engine(file, a, played, director)
        with self.lock:
            if level != self.shape:  # changed while building: the next build has it
                self.pool.submit(self._recalm, file, self.shape)
            self.directed[file] = plan
            self.shows[file] = (a, played, engine, director)
        how = "" if level[:2] == (2, 1) else f", heads {MOVES[level[0]]}, looks held {level[1]}"
        how += f", intensity level {level[4]}" if len(level) > 4 and level[4] != 2 else ""
        print(f"  ✓ {Path(file).name}: {len(plan)} phrases, {a.bpm:.1f} BPM ({director}{how})")


def _programmed(a) -> bool:
    """A cinematic track: planned by its own program (pipeline.get_plan), never by the rules or a model."""
    return getattr(a, "genre", "") == CINEMATIC


def _label(a, director: str) -> str:
    """Which plan the lights use, as the apps name it: a cinematic track's is its program's, not the rules'."""
    return CINEMATIC if _programmed(a) and director != SHOW_PIECE else director
