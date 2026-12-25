"""Register, physically replay and independently grade the fixed joint control opportunities."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import argparse
import fcntl
import os
import platform
import shutil
import time
import uuid

from tests.bench.v21_control_protocol import canonical, require, save
from tests.bench.v21_control_register import history, open_game, register, selected_games, verify
from tests.bench.v21_control_replay import Offline, run_attempt
from tests.bench.v21_control_review import audit, read, verified_game


def checkpoint(directory, game, seal, frames, plan, create_source):
    """Do not overwrite interrupted evidence or accept an unchecked skip marker."""
    pointer = directory / "complete.json"
    completed = sorted(d for d in directory.glob("attempt-*") if (d / "finished.json").is_file())
    require(len(completed) <= 1, "multiple finished attempts for one game")
    if pointer.is_file():
        require(completed, "completion marker without evidence")
        result = verified_game(completed[0], game, seal, frames, plan)
        require(canonical(result) == canonical(read(pointer)), "completion marker changed")
        return "verified_skip", result
    if completed:
        folder = completed[0]
        status = "recovered"
    else:
        folder = directory / ("attempt-" + uuid.uuid4().hex)
        folder.mkdir()
        source = create_source(folder)
        run_attempt(folder, game, seal, frames, plan, source)
        status = "finished"
    result = verified_game(folder, game, seal, frames, plan)
    temporary = directory / (".verified-" + uuid.uuid4().hex)
    save(temporary, result)
    os.replace(temporary, pointer)
    return status, result


def run_game(root, seal, record, joint, bundle, game):
    directory = root / "games" / game
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "worker.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frames, plan = open_game(root, record, joint, game)
        started = time.monotonic_ns()
        state, result = checkpoint(directory, game, seal, frames, plan, lambda folder: Offline(bundle, folder / "sdk"))
        return dict(state=state, elapsed_ns=time.monotonic_ns() - started, result=result)


def run(root, seal, joint, bundle, names, workers):
    record = verify(root, seal, joint, bundle, check_sdk=True)
    joint = joint or Path(record["joint"])
    bundle = bundle or Path(record["bundle"])
    games = selected_games(record, names)
    require(1 <= workers <= len(record["games"]), "invalid number of workers")
    jobs = sorted(games, key=lambda n: -record["details"][n]["planned"]["prefix_receipts"])
    batch = root / "batches" / uuid.uuid4().hex
    batch.mkdir(parents=True)
    save(batch / "start.json", dict(seal=seal, games=games, workers=workers, start_ns=time.time_ns(),
                                    host=platform.node(), free_bytes=shutil.disk_usage(root).free,
                                    joint=str(joint), bundle=str(bundle)))
    done, failures = {}, {}
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
        work = {pool.submit(run_game, root, seal, record, joint, bundle, g): g for g in jobs}
        for future in as_completed(work):
            game = work[future]
            try:
                result = future.result()
            except Exception as exc:
                failures[game] = repr(exc)
                print("failed", game, repr(exc), flush=True)
            else:
                done[game] = result
                print(result["state"], game, result["result"]["sessions"], result["result"]["outcomes"], flush=True)
    require(verify(root, seal, joint, bundle, check_sdk=True) == record, "registration changed")
    save(batch / "result.json", dict(games=done, failures=failures, end_ns=time.time_ns(),
                                     free_bytes=shutil.disk_usage(root).free))
    require(not failures and set(done) == set(games), f"incomplete branch shards: {failures}")
    return done


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    reference = sub.add_parser("history", help="inspect original evidence without any SDK session")
    reference.add_argument("joint", type=Path)
    reference.add_argument("report", type=Path)
    seal = sub.add_parser("register", help="check signatures and freeze the branch population")
    seal.add_argument("joint", type=Path)
    seal.add_argument("signed", type=Path)
    seal.add_argument("root", type=Path)
    seal.add_argument("--bundle", type=Path, required=True)
    seal.add_argument("--mode", choices=("selected", "replay-all"), default="replay-all")
    seal.add_argument("--reverse", type=Path, help="check the opposite query order before freezing")
    for task in ("run", "audit"):
        child = sub.add_parser(task, help="start the official SDK" if task == "run" else "audit physical sessions")
        child.add_argument("root", type=Path)
        child.add_argument("seal")
        child.add_argument("--joint", type=Path)
        child.add_argument("--games", nargs="+")
        if task == "run":
            child.add_argument("--workers", type=int, default=1)
            child.add_argument("--bundle", type=Path)
        else:
            child.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.operation == "history":
        history(args.joint, args.report)
    elif args.operation == "register":
        register(args.joint.resolve(), args.signed.resolve(), args.root.resolve(), args.bundle.resolve(), args.mode,
                 args.reverse.resolve() if args.reverse else None)
    elif args.operation == "run":
        run(args.root.resolve(), args.seal, args.joint, args.bundle, args.games, args.workers)
    else:
        audit(args.root.resolve(), args.seal, args.joint, args.output, args.games)


if __name__ == "__main__":
    main()
