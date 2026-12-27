"""Publish the native solver's committed diagnoses and verified transport status."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import sys
from threading import Event, Thread
import tomllib


WINDOW_SIZE = 5


def window_identity(game, first_event, last_event):
    raw = json.dumps([1, game, first_event, last_event], ensure_ascii=False, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def saved_window_notice(public, path):
    """Read the original supervisor publication, including pre-resume tails."""
    from scripts.v14_public_prefix import public_blob, read_public_file

    notice = json.loads(read_public_file(public, path.relative_to(public))[0])
    kind = notice["kind"]
    if kind == "committed":
        ref = notice["record"]
        original = json.loads(public_blob(public, ref))
        if (any(notice[k] != original[k] for k in ("id","game","start_step","end_step"))
                or notice["status"] != original["phase"]):
            raise ValueError("Committed notification changed its diagnosis")
        name = "committed-"+ref
    elif kind in ("transport","terminal") and notice["reported_by"] == "native_supervisor":
        original = notice
        name = "transport" if kind == "transport" else "terminal-"+notice["status"].lower()
    else:
        raise ValueError("Unknown original window notification")
    identity = window_identity(original["game"], original["first_event"], original["last_event"])
    if (identity != notice["id"] or path != public/"learning/self-diagnosis"/identity/(name+".json")
            or type(notice["recovered"]) is not bool
            or any(type(notice[k]) is not int or notice[k]<0 for k in ("start_step","end_step"))):
        raise ValueError("Window notification changed its original boundary")
    return notice, original


def saved_notice_paths(public, pattern="*.json"):
    directory = public/"learning/self-diagnosis"
    return sorted(p for p in directory.glob("*/"+pattern) if re.fullmatch("[a-f0-9]{64}", p.parent.name))


def notice_projection(public, notice):
    return dict(id=notice["id"], public=str(public), stage=notice["kind"], record=notice.get("record"),
                end_step=notice["end_step"], status=notice["status"], recovered=notice["recovered"])


def receipt_paths(directory, prior):
    """Follow the ordinary contiguous suffix. On resets and gaps rescan once."""
    if prior is None:
        lower = 0
    else:
        stem, sequence = prior.rsplit("-c", 1)
        lower = int(sequence)
        path = directory / f"{stem}-c{lower + 1:09}.json"
        if path.is_file():
            while path.is_file():
                yield path
                lower += 1
                path = directory / f"{stem}-c{lower + 1:09}.json"
            # RESET may have changed the guid in the same publication burst.
            # Ordinary missing successors do not warrant a whole-directory scan.
            if not (directory.parent / "commands" / f"c{lower + 1:09}.json").is_file():
                return
    for path in sorted(directory.glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[-1])):
        if int(path.stem.rsplit("-c", 1)[-1]) > lower:
            yield path


class PublicWindowObserver:
    def __init__(self, public, write, *, recovered=False, feedback=None):
        self.public = public
        self.directory = public / "learning/self-diagnosis"
        self.write = write
        self.recovered = recovered
        self.feedback = feedback
        self.feedback_pending = {}
        self.replay_terminals = recovered and feedback is not None
        self.last_feedback_error = None
        self.enabled = None
        self.preceding = None
        self.actions = []
        self.event_watermark = None
        self.manifest = None
        self.epoch = None
        self.final_state = None
        self.last_error = None
        self.health = None

    def publish(self, identity, name, body):
        path = self.directory / identity / (name+".json")
        exists = path.is_file()
        if not exists:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.write(path, body)
        if self.feedback is not None:
            if exists and body["kind"] == "committed":
                saved, _ = saved_window_notice(self.public, path)
                # Older observations could point at a later manifest which
                # retained the same diagnosis. Use the verified publication
                # for the live check without rewriting that observation.
                body = dict(saved, observation_manifest=body["observation_manifest"])
                self.feedback_pending[path] = body
            else:
                self.feedback_pending[path] = None if exists else body
        if not exists and body.get("kind") in {"transport", "committed", "terminal"}:
            start, end = body["start_step"], body["end_step"]
            print(f'五步诊断 {body["game"]} 第 {start}–{end} 步 {body["status"]} {path}', flush=True)

    def deliver_feedback(self):
        if not self.feedback_pending:
            return
        import sqlite3

        for path, body in tuple(self.feedback_pending.items()):
            try:
                if body is None:
                    body, _ = saved_window_notice(self.public, path)
                self.feedback(body)
                del self.feedback_pending[path]
            except (OSError, ValueError, KeyError, sqlite3.Error) as error:
                if str(error) != self.last_feedback_error:
                    print(f"Codex 待办投影尚未写入 {self.public} {error}", file=sys.stderr, flush=True)
                    self.last_feedback_error = str(error)
                if isinstance(error, (OSError, sqlite3.Error)):
                    break
        if not self.feedback_pending:
            self.last_feedback_error = None

    def ingest_receipts(self, *, final=False):
        from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
        from scripts.v14_public_prefix import check_event_names, confirmed_public_response, read_public_file

        directory = self.public / "events"
        if not directory.is_dir():
            return
        stamp = directory.stat().st_mtime_ns
        if not final and stamp == self.event_watermark:
            return
        previous = self.preceding[0]["event_id"] if self.preceding and not final else None
        paths = receipt_paths(directory, previous)
        lower = self.preceding[0]["sequence"] if self.preceding else 0
        for path in paths:
            if int(path.stem.rsplit("-c",1)[-1]) <= lower:
                continue
            event = json.loads(read_public_file(self.public,path.relative_to(self.public))[0])
            check_event_names(event)
            before = None if self.preceding is None else self.preceding[0]["event_id"]
            if event["event_id"] != path.stem or event["before_ref"] != before:
                raise ValueError("A window transport receipt changed its original predecessor")
            command = json.loads(read_public_file(
                self.public, Path("commands")/(event["command_ref"]+".json"))[0])
            game = event["version_refs"]["game"]
            check_receipt_command(command,event,game,allow_sent=True)
            response = confirmed_public_response(self.public,event,command)
            decision = None
            if event["action"]["id"]:
                if (self.preceding is None or event["action"]["id"] not in self.preceding[1]["available_actions"]
                        or event.get("dispatch") is None):
                    raise ValueError("A window transport action lost its legal frozen dispatch")
                decision = check_dispatch_seal(self.public,event,command,self.preceding)
                self.actions.append(event)
            if self.health is not None:
                self.health.accept(event, decision, self.preceding[1] if self.preceding else None, response)
            self.preceding = event,response
            if event["action"]["id"] and len(self.actions)%WINDOW_SIZE==0:
                self.publish_boundary("recovered_confirmation" if self.recovered else "confirmed",terminal=False)
        self.event_watermark = stamp

    def publish_boundary(self, state, *, terminal):
        n = len(self.actions)
        if n:
            start = ((n-1)//WINDOW_SIZE)*WINDOW_SIZE+1
            first, last = self.actions[start-1], self.actions[-1]
        else:
            start = 0
            first = last = self.preceding[0] if self.preceding else None
        game = self.game if first is None else first["version_refs"]["game"]
        first_ref = first["event_id"] if first else None
        last_ref = last["event_id"] if last else None
        identity = window_identity(game,first_ref,last_ref)
        epoch = self.epoch if self.epoch is not None and last is not None and self.epoch["sequence"] <= last["sequence"] else None
        progress = (epoch or {}).get("cognitive_progress") or {}
        rows = self.actions[start-1:] if n else []
        open_work = progress.get("open") or {}
        absorbed = (progress.get("counts") or {}).get("N")
        adjudicated = None if absorbed is None else [
            row["event_id"] for step, row in enumerate(rows, start)
            if step <= absorbed and row["event_id"] not in open_work]
        body = dict(schema_version=1,id=identity,game=game,start_step=start,end_step=n,
                    first_event=first_ref,last_event=last_ref,kind="terminal" if terminal else "transport",status=state,
                    cognitive_manifest=self.manifest if epoch is not None else None,cognitive_confirmed=progress.get("confirmed"),
                    cognitive_completed=progress.get("completed"),open=progress.get("open"),
                    reported_by="native_supervisor",recovered=self.recovered)
        body.update(transport_confirmed=last_ref, cognition_absorbed_step=absorbed,
                    adjudicated=adjudicated,
                    awaiting_ingestion=None if absorbed is None else [row["event_id"]
                        for step, row in enumerate(rows, start) if step > absorbed])
        if terminal:
            body["public_state"] = self.preceding[1]["state"] if self.preceding else None
            body["terminal_event"] = self.preceding[0]["event_id"] if self.preceding else None
        elif epoch is None:
            body["absorption"] = "as_of_unavailable"
        elif progress.get("confirmed") != last_ref:
            body["absorption"] = "awaiting_ingestion"
        elif last_ref in (progress.get("open") or {}):
            body["absorption"] = "awaiting_adjudication"
        else:
            body["absorption"] = "adjudicated"
        name = "terminal-"+state.lower() if terminal else "transport"
        self.publish(identity,name,body)

    def publish_committed(self):
        from scripts.v14_public_prefix import public_blob, read_public_file

        path = Path("learning/cognitive-current.json")
        if not (self.public/path).is_file():
            return
        head = json.loads(read_public_file(self.public,path)[0])["manifest"]
        if head == self.manifest:
            return
        epoch = json.loads(public_blob(self.public,head))
        current = epoch.get("self_diagnosis")
        records = []
        if current:
            ref = current["record"]
            known = (self.epoch or {}).get("self_diagnosis") or {}
            while ref is not None and ref != known.get("record"):
                body = json.loads(public_blob(self.public,ref))
                if body["id"] != window_identity(body["game"],body["first_event"],body["last_event"]):
                    raise ValueError("Committed window identity differs from its original public range")
                records.append((ref,body))
                ref = body["previous_record"]
        publications = {}
        if records:
            cursor, commit = head, epoch
            for ref, body in records:
                while (commit["parent"] != body["parent"] or commit["event"] != body["raw_cutoff"]
                       or commit["changes"]["phase"] != body["phase"]):
                    cursor = commit["parent"]
                    if cursor is None:
                        raise ValueError("Committed window lost its original publication")
                    commit = json.loads(public_blob(self.public, cursor))
                if commit["self_diagnosis"]["record"] != ref:
                    raise ValueError("Committed window publication changed its record")
                publications[ref] = cursor
        for ref, body in reversed(records):
            current_record = ref==current["record"]
            self.publish(body["id"],"committed-"+ref,dict(schema_version=1,id=body["id"],game=body["game"],
                start_step=body["start_step"],end_step=body["end_step"],status=body["phase"],
                kind="committed",record=ref,observation_manifest=publications.get(ref,head if current_record else None),
                recovered=self.recovered))
        self.manifest,self.epoch = head,epoch

    def observe(self, *, final=False):
        from scripts.v14_public_prefix import read_public_file

        try:
            if self.enabled is None:
                session = Path("learning/session.json")
                has_contract = (self.public/session).is_file()
                if not has_contract and not final:
                    return
                launch = json.loads(read_public_file(self.public,session)[0]) if has_contract else {}
                self.enabled = launch.get("self_diagnosis_version") in (1, 2, 3) or not has_contract and final
                if self.enabled:
                    config = tomllib.loads(read_public_file(self.public,"agent.toml")[0].decode())
                    self.game = config["environment"]["game_id"]
                    if launch.get("common_action_version", 0) >= 56 and not launch.get("frozen", False):
                        from scripts.v22_live_health import LiveHealth
                        self.health = LiveHealth(self.public, self.write, self.game, WINDOW_SIZE)
            if self.enabled:
                self.publish_committed()
                self.ingest_receipts(final=final)
                if self.replay_terminals:
                    # The receipt and manifest walks cover complete windows.
                    # An earlier terminal tail may now be inside a longer window.
                    for path in saved_notice_paths(self.public, "terminal-*.json"):
                        self.feedback_pending.setdefault(path, None)
                    self.replay_terminals = False
                if final:
                    self.publish_boundary(self.final_state or "supervisor_interrupted",terminal=True)
                    if self.health is not None:
                        self.health.snapshot(final=True)
                self.deliver_feedback()
            self.last_error = None
        except FileNotFoundError:
            # The original writer may still be between two atomic publications.
            if not final:
                return
            self._error("Missing original window publication input")
        except (OSError, ValueError, KeyError) as error:
            self._error(str(error))

    def _error(self, message):
        if self.health is not None:
            self.health.fail(message)
        if message != self.last_error:
            print(f"五步诊断监视失败 {self.public} {message}",file=sys.stderr,flush=True)
            self.last_error = message


@contextmanager
def watch_public_windows(public, write, *, recovered=False, feedback=None):
    # A slow feedback consumer must never delay reading the next publication.
    pending = SimpleQueue()
    observer = PublicWindowObserver(public,write,recovered=recovered,feedback=pending.put if feedback else None)
    stop = Event()

    def deliver():
        import sqlite3
        failed = {}
        while True:
            try:
                notice = pending.get(timeout=1)
            except Empty:
                notice = {}
            if notice:
                failed[(notice["id"], notice["kind"], notice.get("record"), notice["status"])] = notice
            for key, item in tuple(failed.items()):
                try:
                    feedback(item)
                    del failed[key]
                except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
                    print(f"Codex 待办投影尚未写入 {public} {exc}", file=sys.stderr, flush=True)
            if notice is None:
                return

    def watch():
        while not stop.is_set():
            observer.observe()
            stop.wait(0.25)

    thread = Thread(target=watch,name="public-window-observer")
    if feedback:
        consumer = Thread(target=deliver,name="public-window-feedback")
        consumer.start()
    thread.start()
    try:
        yield observer
    finally:
        stop.set()
        thread.join()
        try:
            observer.observe(final=True)
        finally:
            if feedback:
                pending.put(None)
                consumer.join()
