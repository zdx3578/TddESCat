"""Forward physical branches from a new official session for every distinct intervention."""

from collections import Counter
from hashlib import sha256
import gzip
import logging
import os
import platform
import resource
import time

from tests.bench.v21_control_protocol import RESET, Receipt, canonical, digest, require, save, validate_reply


class SDKFailure(RuntimeError):
    """A public call failed. Retain it as an unresolved branch and continue the frozen panel."""


def public_call(method):
    def call(*args):
        try:
            return method(*args)
        except (MemoryError, RecursionError):
            raise
        except Exception as exc:
            raise SDKFailure(f"{type(exc).__name__}: {exc}") from exc
    return call


class Offline:
    """Use public SDK entry points only. No environment copy, seek, or cached prefix."""

    def __init__(self, bundle, destination):
        from arc_agi import Arcade, OperationMode
        from arcengine import GameAction
        import numpy as np

        self.np = np
        self.make_action = GameAction.from_id
        self.arcade = Arcade(operation_mode=OperationMode.OFFLINE,
                             environments_dir=str(bundle / "environment_files"),
                             recordings_dir=str(destination), logger=logging.getLogger("v21_control"))
        require(self.arcade.operation_mode == OperationMode.OFFLINE, "not an offline SDK")
        self.current = None

    def observe(self, reply):
        require(reply is not None, "missing SDK observation")
        frames = self.np.asarray(reply.frame)
        require(frames.ndim == 3 and frames.size and frames.dtype.kind in "ui", "invalid public windows")
        if frames.dtype != self.np.uint8:
            require(frames.min() >= 0 and frames.max() < 256, "non-byte pixel")
        echo = reply.action_input
        header = dict(state=reply.state.name, levels_completed=reply.levels_completed, win_levels=reply.win_levels,
                      full_reset=reply.full_reset, available_actions=list(reply.available_actions),
                      action_input=dict(id=echo.id.value, data=dict(echo.data)))
        return Receipt(header, frames.shape[1], frames.shape[2], frames.astype(self.np.uint8, copy=False).tobytes())

    @public_call
    def start(self, game):
        env = self.arcade.make(game)
        require(env is not None and env is not self.current, "not a fresh physical session")
        self.current = env
        return self.observe(env.observation_space)

    @public_call
    def apply(self, command):
        if command == RESET:
            return self.observe(self.current.reset())
        a, x, y = command
        require(a in self.current.observation_space.available_actions, "command absent in SDK")
        data = {"x": x, "y": y} if a == 6 else {}
        return self.observe(self.current.step(self.make_action(a), data=data))


def discrepancy(expected, reply):
    for key in expected.header:
        if canonical(expected.header[key]) != canonical(reply.header.get(key)):
            return dict(field=key, expected=expected.header[key], actual=reply.header.get(key))
    shape = (expected.height, expected.width, len(expected.pixels))
    actual = (reply.height, reply.width, len(reply.pixels))
    if shape != actual:
        return dict(field="shape", expected=list(shape), actual=list(actual))
    for i, (a, b) in enumerate(zip(expected.pixels, reply.pixels, strict=True)):
        if a != b:
            window, pos = divmod(i, expected.height * expected.width)
            y, x = divmod(pos, expected.width)
            return dict(field="pixel", window=window, x=x, y=y, expected=a, actual=b)
    return None


def execute_branch(source, frames, item, command):
    """Stop on the first public mismatch. A differing prefix must never receive the intervention."""
    require(1 <= command[0] <= 6 and command in item.commands, "unregistered intervention")
    started, cpu = time.monotonic_ns(), time.process_time_ns()
    costs = Counter(sessions=1)
    chain = b""
    status = "ok"
    difference = None
    for index in range(item.index + 1):
        terminal = index == item.index
        step = command if terminal else frames[index].command
        costs["resets" if step == RESET else "isolated" if step[0] == 7 else "ordinary"] += 1
        costs["interventions" if terminal else "prefix_receipts"] += 1
        try:
            reply = source.start(item.capture) if not index else source.apply(step)
        except SDKFailure as error:
            costs["failed_calls"] += 1
            reply = None
            status = "sdk_error"
            difference = dict(field="sdk", reason=str(error))
            break
        costs["windows"] += len(reply.pixels) // (reply.height * reply.width)
        if terminal:
            try:
                validate_reply(reply, command)
            except ValueError as exc:
                status = "invalid_reply"
                difference = dict(field="reply", reason=str(exc))
            break
        expected = frames[index].reply
        if reply != expected:
            status = "divergence"
            difference = discrepancy(expected, reply)
            break
        # Hash each actual header, shape and frame sequence in its replay order.
        chain = sha256(chain + canonical(step) + reply.fingerprint()).digest()
        require(chain.hex() == frames[index].chain, "inconsistent prefix hash")
        costs["matched"] += 1
    return dict(status=status, at=index, chain=chain.hex(), difference=difference,
                receipt=reply.pack() if reply is not None else None,
                costs=costs, wall_ns=time.monotonic_ns() - started, cpu_ns=time.process_time_ns() - cpu)


def offer(item, branches, plan_sha, frames):
    return dict(kind="offer", step=item.step, plan=plan_sha, prefix=frames[item.index - 1].chain,
                count=item.index, branches=list(branches.items()))


def emit(stream, row):
    stream.write(canonical(row) + b"\n")
    stream.flush()


def run_attempt(folder, game, seal, frames, plan, source):
    started = time.time_ns()
    save(folder / "start.json", dict(game=game, seal=seal, started_ns=started, host=platform.node(),
                                     pid=os.getpid()))
    costs = Counter()
    count = 0
    outcomes = Counter()
    ledger = folder / "branches.jsonl.gz"
    journal = folder / "progress.jsonl"
    with gzip.open(ledger, "xb", compresslevel=3) as stream, journal.open("xb") as log:
        for item, _, branches, signed in plan:
            emit(stream, offer(item, branches, signed, frames))
            for command, roles in branches.items():
                count += 1
                request = dict(session=count, step=item.step, command=command, roles=roles)
                # The complete signed slice predates the run. This append also identifies interrupted work.
                emit(log, dict(kind="start", time_ns=time.time_ns(), **request))
                try:
                    result = execute_branch(source, frames, item, command)
                except Exception as exc:
                    emit(log, dict(kind="error", **request, reason=repr(exc), time_ns=time.time_ns()))
                    raise
                emit(stream, dict(kind="result", **request, **result))
                emit(log, dict(kind="end", **request, status=result["status"], costs=result["costs"],
                               time_ns=time.time_ns()))
                costs.update(result["costs"])
                state = result["status"]
                if state != "ok" and not outcomes[state]:
                    print("branch", game, item.step, command, state, result["at"], result["difference"], flush=True)
                outcomes[state] += 1
            if item.step % 50 == 0:
                print("physical", game, item.step, count, costs["prefix_receipts"], dict(outcomes), flush=True)
    raw = dict(game=game, seal=seal, counts=costs, sessions=count, outcomes=outcomes, ended_ns=time.time_ns(),
               started_ns=started, host=platform.node(),
               worker_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               files={p.name: digest(p) for p in (ledger, journal, folder / "start.json")})
    save(folder / "finished.pending", raw)
    os.replace(folder / "finished.pending", folder / "finished.json")
    return raw
