"""A light show per track: analysis and plan built in the background the first time a track appears."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from amadeus import aikey
from amadeus.director.astra import NAME as ASTRA
from amadeus.director.cinematic import NAME as CINEMATIC
from amadeus.director.style import SetGenre
from amadeus.director.timecode import NAME as SHOW_PIECE
from amadeus.engine import Engine
from amadeus.show.jobs import PLAN, SHOW, STEMS, Jobs

MOVES = ("calm", "moderate", "as directed")
WRITING_S = 1.0  # a show takes longer than this to write: its deck and the log say so
AS_MADE = (2, 1, True, False, 2)  # a plan as its director made it (show/arc.py, plan_shape)
SLOW_S = 60.0  # a show still being written after this long: the log says what may help
PART_AHEAD_S = 45.0  # part of Astra's show plays when it says enough for this much of the song from here…
PART_ENDS_S = 25.0  # …and the next, longer part when less than this is left of it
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
        self.scoring: dict[str, bool] = {}  # tracks GPT-6.3 Astra was asked to score (once each): still listening?
        self.scored: dict[str, str] = {}  # …as what: a groove or calm music (reading.kind_of)
        self.asked: dict[tuple, bool] = {}  # (track, named show) GPT-6.3 Astra was asked to direct: still listening?
        self.early: set[str] = set()  # …asked while the track's instruments were still being separated
        self.making: set[str] = set()  # a show of part of its answer is being made for these
        self.heard: set[str] = set()  # tracks with its plan
        self.at: dict[str, float] = {}  # file → where it plays, in seconds (the live loop says so)
        self.parts: dict[str, float] = {}  # file → until where the show made of part of Astra's answer goes
        self.reshaping: set[str] = set()  # tracks being planned again for a new shape (the night card says so)
        self.failed: dict[str, float] = {}  # file → when preparing it last failed
        self.stood_in: dict[str, float] = {}  # file → when the rules last stood in for the model (asked again later)
        self.status: dict[str, dict] = {}  # file → progress per step, for the visualiser
        self.pool = Jobs()  # (the playing track first)
        self.lock = threading.Lock()
        self.remembering = threading.Lock()
        self.set_genre = SetGenre()  # the set's genre: tracks of a genre share a house style
        self.shape = (2, 1, True, False, 2)  # the show arc's shape for the plans (show/arc.py, plan_shape)
        self.directed: dict[str, list] = {}  # file → the director's plan, before calming
        self.timecoded: dict[str, bool] = {}  # file → its song plays as a timecode show (timecode/songs.py)
        self.songs: list[dict] = []  # those songs, for the apps' list: a new list when one changed or was written
        self.named = ""  # the DJ's named show (director/style.py, NAMED): every track lit in it
        from amadeus.show import looklog
        from amadeus.show.repertoire import Repertoire

        self.repertoire = Repertoire(lambda since: looklog.read(since=since))  # tonight's head movements

    def _style_genre(self, file: str, director: str = ""):
        if self.named:
            return self.named
        if director == ASTRA:  # (the track's own: another set around it is no reason to pay for it again)
            return None
        return lambda a: self.set_genre.genre_for(file, a.genre, a.genre_source)

    def wanted(self, file: str = "") -> str:
        """The director the tracks are planned by: the decision model. For `file`: the timecode show's when that song
        is switched on, Astra once it has heard that track, when it may direct (`_let_astra_direct`)."""
        if self.timecoded.get(file):
            return SHOW_PIECE
        return ASTRA if file in self.heard and astra_directs() else self.director

    def set_director(self, director: str):
        """Switch decision model: every known track gets a plan from the new one (cached plans are instant)."""
        if director == self.director:
            return
        print(f"  ⇄ decision model: {self.director} → {director}")
        self.director = director
        if director != "openai":
            aikey.not_needed()
        self._replan()

    def set_timecode(self, file: str, on: bool):
        """This song as a timecode show or not, from now on: it alone is planned and written again (the show it has
        keeps playing until the new one is ready). On again after it failed: once more."""
        again = on and self.status.get(file, {}).get("timecode") == "failed"
        if self.timecoded.get(file, False) == on and not again:
            return
        print(f"  ⇄ {Path(file).name}: timecode show {'on' if on else 'off'}", flush=True)
        self.timecoded[file] = on
        self._step(file, timecode="waiting" if on else None)
        if not on:
            self.stood_in.pop(file, None)
        threading.Thread(target=self._remember, args=(file,), daemon=True, name="timecode-song").start()
        with self.lock:  # (a track being prepared notices by itself)
            if file not in self.shows or file in self.pending:
                return
            self.pending.add(file)
        self.pool.submit(self._build, file, False)

    def _remember(self, file: str):
        from amadeus.timecode import songs

        with self.remembering:  # (one at a time, each as the song is switched by then)
            try:
                songs.put(file, self.timecoded.get(file, False))
            except (OSError, SystemExit) as e:
                print(f"  ⚠ {Path(file).name}: its timecode setting could not be saved: {e}", flush=True)
        self.list_songs()

    def list_songs(self):
        """Look up which songs play as a timecode show, and which are written for this set on this rig."""
        from amadeus.timecode import songs

        self.songs = songs.listed(self.rig)

    def drop_song(self, song: str):
        """A song switched off from the list, on a deck or not."""
        from amadeus.timecode import songs

        for file in songs.drop(song):
            if self.timecoded.get(file):
                self.set_timecode(file, False)
        self.list_songs()

    def set_named(self, key: str):
        """The DJ's named show (a key of style.NAMED, "": none): every known track is planned again in it (the
        old show keeps playing until the new one is ready)."""
        if key == self.named:
            return
        print(f"  ⇄ named show: {key or 'off'}", flush=True)
        self.named = key
        self._replan()

    def _in_style(self, a, file: str = "") -> bool:
        """Is this analysis' plan lit in the named show as it is now (or in no named show, when none is on)?"""
        from amadeus.director.style import NAMED

        if self.timecoded.get(file) or _programmed(a):  # a program of its own: no style at all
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
            files = [f for f in self.shows if f in self.directed and self.shows[f][3] != SHOW_PIECE]  # (as made)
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

    def follow(self, playing, on_deck):
        """The tracks heard now, loudest first, and all on a deck (every frame): they are prepared first, and a
        playing one without a show gets the helpers at the show's own priority."""
        self.pool.prefer(playing, on_deck)
        if self.helpers is not None:
            self.helpers.hurry(self.pool.first_show_waits())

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
            print(f"  ✓ {Path(file).name}: written again", flush=True)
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
        since = st.pop("since", None)
        if since is not None and "running" in (st.get("stems"), st.get("ai")):  # (no clock once done)
            st["elapsed"] = round(time.monotonic() - since)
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
                if state == "running" or (step, state) == ("timecode", "waiting"):  # (not at work for ever)
                    self._step(file, **{step: "failed"})
            again = "the show it has plays on" if file in self.shows else f"trying again in {RETRY_S:.0f} s"
            print(f"  ⚠ could not prepare {Path(file).name}: {e} ({again})")
        finally:
            if then is None:  # (else still being prepared: the next step waits its turn)
                with self.lock:
                    self.pending.discard(file)
                    show = self.shows.get(file)
                    # its timecode show switched on or off just as this ended: once more (not after a failure)
                    late = show is not None and (show[3] == SHOW_PIECE) != bool(self.timecoded.get(file))
                    late = late and self.status.get(file, {}).get("timecode") != "failed"
                    if late:
                        self.pending.add(file)
                if late:
                    self.pool.submit(self._build, file, False)

    def _quick(self, file: str) -> str:
        """The show that needs no model, installed; gives the director that planned it."""
        from amadeus.pipeline import get_plan

        piece = bool(self.timecoded.get(file)) and self._written(file)  # (else the rules' plays while it is written)
        quick = SHOW_PIECE if piece else "rules"  # (the timecode show needs no model either)
        heard = self.helpers.listen(file, piece) if self.helpers is not None else None
        a, plan = get_plan(Path(file), quick, False, rig=self.rig, style_genre=self._style_genre(file), analysis=heard)
        self._step(file, analysis="done")
        self._install(file, a, plan, _label(a, quick))
        return quick

    def _first_show(self, file: str) -> tuple:
        self._step(file, analysis="running")
        self._look_up(file)
        done = self._quick(file)
        if done == "rules" and self.wanted(file) == "openai" and aikey.missing():
            self._step(file, ai="n/a")  # no key: these are the rules, not a quick plan until the model's
        return STEMS, self._instruments, done

    def _written(self, file: str) -> bool:
        from amadeus.timecode import songs

        return self.status.get(file, {}).get("timecode") != "failed" and songs.saved([file], self.rig)

    def _look_up(self, file: str):
        """Is this song remembered as a timecode show? (Switched at the deck meanwhile: that counts.)"""
        from amadeus.timecode import songs

        try:
            if self.timecoded.setdefault(file, songs.on(file)):
                self._step(file, timecode="waiting")
        except (OSError, SystemExit) as e:  # (its analysis will say what is wrong with the file)
            print(f"  ⚠ {Path(file).name}: {e}", flush=True)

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
        restyled = a is not None and not self._in_style(a, file)
        other = showing is not None and (showing[3] == SHOW_PIECE or restyled)
        if done is None and other and not self.timecoded.get(file):
            # the timecode show switched off, or a named show on or off: the rules' show at once (a model's plan can
            # take minutes, or fail), then on to the model's
            a, plan = get_plan(Path(file), "rules", False, rig=self.rig, style_genre=self._style_genre(file))
            if not self.timecoded.get(file):
                self._install(file, a, plan, _label(a, "rules"))
                done = "rules"
        self._let_astra_direct(file, a)
        # (re)build until the plan of the CURRENT model, in the current named show, is installed
        while self.wanted(file) != done or (a is not None and not self._in_style(a, file)):
            director = self.wanted(file)
            # no key: the rules would stand in for the model, and their show is installed already
            no_key = director == "openai" and done == "rules" and aikey.missing()
            if director not in ("rules", SHOW_PIECE) and not _programmed(a) and not no_key:
                self._step(file, ai="running", ai_done=0, ai_total=0, ai_model=director)
            try:
                a, plan = get_plan(
                    Path(file),
                    director,
                    False,
                    cancel=lambda d=director, n=self.named: self.wanted(file) != d or self.named != n,
                    rig=self.rig,
                    style_genre=self._style_genre(file, director),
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
            elif director == self.wanted(file) and _programmed(a) and director not in (SHOW_PIECE, ASTRA):
                # a cinematic track is lit by its own program, whichever model is chosen: the model is never
                # asked, so it didn't fail either (and its show is installed already, unless it is planned again)
                if done != "rules":
                    self._install(file, a, plan, _label(a, director))
                self.stood_in.pop(file, None)
                if director != "rules":
                    self._step(file, ai="n/a")
            elif director == self.wanted(file):
                model = director in ("openai", ASTRA) or director.startswith("ollama")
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
        if self.asked.get((file, self.named)) and not self.timecoded.get(file):  # (Astra still listens)
            self._step(file, ai="running", ai_done=0, ai_total=0, ai_model=ASTRA)

    def _part_plays(self, file: str, until: float) -> bool:
        """Astra's answer comes in, enough for the song up to `until`: make the show of that much now? Only for a
        song that plays (for one that waits on its deck the whole show comes soon enough), and not for every bit
        more: making a show and taking over is work, and each time the heads travel."""
        at, had = self.at.get(file), self.parts.get(file)
        if at is None or until < at + PART_AHEAD_S:
            return False
        return had is None or had < at + PART_ENDS_S

    def _install_part(self, file: str, make, until: float, named: str) -> None:
        try:
            if self.timecoded.get(file) or self.named != named or not self.asked.get((file, named)):
                return  # (something else is wanted by now, or the whole answer is there)
            a, plan = make(self.shows[file][0])  # (its instruments may have come in since it was asked)
            self._install(file, a, plan, ASTRA)
            self.parts[file] = until
        finally:
            self.making.discard(file)

    def _let_astra_direct(self, file: str, a, early: bool = False) -> None:
        """An experiment (Settings › Director): GPT-6.3 Astra directs the track, by its own phrases. It listens for
        half a minute or more, on a thread of its own (no other track waits for it); meanwhile the chosen director's
        show plays, then Astra's is faded in: for a song that plays, the part there is first (`_part_plays`). Asked
        once a track; its plan is kept. `early`: beside the separation of the instruments, which its request doesn't
        depend on; its plan is made when both are there."""
        from amadeus.pipeline import get_plan

        if self.timecoded.get(file) or not astra_directs():
            return
        named, name = self.named, Path(file).name

        def partly(until: float, make):
            if not self._part_plays(file, until):
                return
            with self.lock:
                if file in self.pending or file not in self.shows:  # (a build on its way: at the next bit)
                    return
                self.pending.add(file)
            self.making.add(file)
            self.pool.submit(self._step_of, file, self._install_part, make, until, named)

        def plan(saved_only: bool):
            return get_plan(Path(file), ASTRA, False, rig=self.rig, style_genre=self._style_genre(file, ASTRA),
                            saved_only=saved_only, analysis=a, partly=None if saved_only else partly,
                            listen=early)[1]  # fmt: skip

        if plan(saved_only=True) is not None:
            if early:
                return  # (its instruments first: the plan is made of all there is)
            self.heard.add(file)
            return
        self.heard.discard(file)
        if self.asked.get((file, named)) is False and file in self.early:
            del self.asked[file, named]  # (it answered for another genre than the instruments made of it: once more)
        if (file, named) in self.asked or not aikey.may_ask():
            return
        self.asked[file, named] = True
        self.early.discard(file)
        if early:
            self.early.add(file)
            self._step(file, ai="running", ai_done=0, ai_total=0, ai_model=ASTRA)

        def ask():
            print(f"  ⧗ {name}: GPT-6.3 Astra listens to it, to direct it …", flush=True)
            try:
                got = plan(saved_only=False)
                refused = not (got or {}).get("blocks") if early else aikey.stood_in(got, ASTRA)
            except Exception as e:  # noqa: BLE001 - the show that plays stays
                print(f"  ⚠ {name}: {e}")
                refused = True
            self.asked[file, named] = False
            if refused:
                self.early.discard(file)
                print(f"  ⚠ {name}: GPT-6.3 Astra didn't direct it: the {self.director} show stays", flush=True)
                show = self.shows.get(file)
                self._step(file, ai="done" if show and show[3] == "openai" else "failed" if aikey.problem() else "n/a")
                if aikey.problem():  # (the key: once more when it may work again)
                    del self.asked[file, named]
                    self.stood_in[file] = time.monotonic()
                if file not in self.parts and file not in self.making:
                    return  # (else: from the part of its show that plays, back to the director's)
            for _ in range(60):  # (a build of this track on its way ends first)
                if self.timecoded.get(file) or self.named != named:
                    return
                with self.lock:
                    free = file not in self.pending
                    if free and early and file in self.heard and file not in self.parts:
                        return  # (it answered before the instruments were there: that build made its show)
                    if free:
                        self.pending.add(file)
                if free:
                    self.pool.submit(self._build, file, False)
                    return
                time.sleep(1.0)

        threading.Thread(target=ask, daemon=True, name="astra-direct").start()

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
        show = self.shows.get(file)
        if show is not None and self.timecoded.get(file):
            self._let_astra_write(file, show[0])  # (a groove or not, all it is asked by: 113 of 113 stayed the same)
        elif show is not None and _sure(show[0]):
            self._let_astra_direct(file, show[0], early=True)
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

    def _shape(self, director: str) -> tuple:
        """The show arc's shape for this director's plans; a timecode show plays its plan as made."""
        return AS_MADE if director == SHOW_PIECE else self.shape

    def _level(self, director: str) -> int | None:
        shape = self._shape(director)
        return shape[4] if len(shape) > 4 else None

    def _engine(self, file: str, a, played, director: str):
        """The track's engine. A timecode show is written then (or loaded, when one written for this is saved):
        the deck's status says which step it is at, and whether it was written now or played from the store."""
        options = {"real_output": self.real_output, "fog_carry": True, "level": self._level(director)}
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
        self.list_songs()
        self._let_astra_write(file, a)
        self._step(file, timecode_by=self._written_by(file, engine))
        return engine

    def _written_by(self, file: str, engine) -> str:
        """Whose timecode show plays, for the deck's card: "astra", "amadeus", or "listening" (Amadeus' own plays while
        Astra listens). "": the experiment is off, there is nothing to tell apart."""
        from amadeus.timecode import reading

        if getattr(engine, "tc_reading", None):
            return "astra"
        if not reading.chosen():
            return ""
        return "listening" if self.scoring.get(file) else "amadeus"

    def _let_astra_write(self, file: str, a) -> None:
        """An experiment (Settings › Director): GPT-6.3 Astra scores the track in the background, meanwhile Amadeus'
        own timecode show plays; then its show is written and faded in, for a song that plays the part there is first.
        Asked once a track, while its instruments are still being separated: they don't change what is asked."""
        from amadeus.timecode import reading

        kind = reading.kind_of(a)
        if self.scoring.get(file) or (file in self.scoring and self.scored.get(file, kind) == kind):
            return
        if not reading.missing(a):
            return
        self.scoring[file], self.scored[file] = True, kind

        def partly(until: float):
            if self.wanted(file) == SHOW_PIECE and self._part_plays(file, until) and self.retrain(file):
                self.parts[file] = until

        def ask():
            name = Path(file).name
            print(f"  ⧗ {name}: GPT-6.3 Astra listens to it for its timecode show …", flush=True)
            failed = False
            try:
                reading.get(a, partly)
            except Exception as e:  # noqa: BLE001 - the show that plays stays
                failed = True
                self._step(file, timecode_by="amadeus")
                print(f"  ⚠ {name}: GPT-6.3 Astra wrote no show ({e}): Amadeus' own stays", flush=True)
            self.parts.pop(file, None)
            self.scoring[file] = False
            for _ in range(60):  # (a build of this track on its way ends first)
                with self.lock:
                    show, free = self.shows.get(file), file not in self.pending
                plays = getattr(show[2], "tc_reading", None) if show else None
                if free and (not plays if failed else plays and "until" not in plays):
                    return  # (our own plays; or it answered before the instruments were there, and that build wrote it)
                if self.wanted(file) != SHOW_PIECE or self.retrain(file):
                    return
                time.sleep(1.0)

        threading.Thread(target=ask, daemon=True, name="astra-score").start()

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

        level = self._shape(director)
        played = shape_plan(self._tonight(file, a, plan, director), level)
        engine = self._engine(file, a, played, director)
        with self.lock:
            if level != self._shape(director):  # changed while building: the next build has it
                self.pool.submit(self._recalm, file, self.shape)
            self.directed[file] = plan
            self.shows[file] = (a, played, engine, director)
            self.parts.pop(file, None)  # (a whole show, or `_install_part` says how far it goes)
            if until := (getattr(engine, "tc_reading", None) or {}).get("until"):
                self.parts[file] = until  # (a timecode show of the part of Astra's score there was)
        how = "" if level[:2] == (2, 1) else f", heads {MOVES[level[0]]}, looks held {level[1]}"
        how += f", intensity level {level[4]}" if len(level) > 4 and level[4] != 2 else ""
        print(f"  ✓ {Path(file).name}: {len(plan)} phrases, {a.bpm:.1f} BPM ({director}{how})")


def astra_directs() -> bool:
    """Is GPT-6.3 Astra switched on for the shows (the same switch as for the timecode shows)?"""
    from amadeus.timecode import reading

    return reading.chosen()


def _sure(a) -> bool:
    """Does its genre stay what it is once the instruments are separated? Then so does what Astra is asked. Known by
    name, or a club track by its sound: 50 of 50 did. A song's (pop, rock, latin) or an unknown one: 14 of 45 didn't."""
    from amadeus.audio.form import CLUB_GENRES

    source = getattr(a, "genre_source", "")
    return source in ("you", "ai", "tag") or (source == "sound" and a.genre in CLUB_GENRES)


def _programmed(a) -> bool:
    """A cinematic track: planned by its own program (pipeline.get_plan), never by the rules or a model."""
    return getattr(a, "genre", "") == CINEMATIC


def _label(a, director: str) -> str:
    """Which plan the lights use, as the apps name it: a cinematic track's is its program's, not the rules'."""
    return CINEMATIC if _programmed(a) and director != SHOW_PIECE else director
