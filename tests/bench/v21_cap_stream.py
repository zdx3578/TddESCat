"""Stream issued commands and public frames from one round of V21 SDK captures.

The filename on reset identifies the source for reporting only. All frames in a
receipt are concatenated in return order, each in row-major unsigned bytes.
An in-game reset has an unpaired observation with the last command number.
"""

import argparse
import gzip
import json
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def command_from_dispatch(value, menu):
    command = value["action"]
    require(isinstance(command, list) and len(command) == 3
            and all(type(field) is int for field in command), "invalid issued command")
    action, column, row = command
    require(action in menu, "command outside the preceding public menu")
    if action == 6:
        require(0 <= column < 64 and 0 <= row < 64, "click outside the SDK screen")
    else:
        require(column == row == -1, "unexpected coordinates on a simple action")
    return command


def observation(receipt, command, previous):
    action, column, row = command
    echo = receipt["action_input"]
    expected = {"x": column, "y": row} if action == 6 else {}
    require(type(echo["id"]) is int and echo["id"] == action and echo["data"] == expected
            and all(type(coord) is int for coord in echo["data"].values()), "command echo mismatch")
    state, level = receipt["state"], receipt["levels_completed"]
    require(state in ("NOT_FINISHED", "GAME_OVER", "WIN") and type(level) is int
            and level >= 0 and type(receipt["full_reset"]) is bool, "invalid public state")
    require(action or state != "GAME_OVER", "reset did not return a playable state")
    menu = receipt["available_actions"]
    require(isinstance(menu, list) and all(type(code) is int and 1 <= code <= 7 for code in menu)
            and len(set(menu)) == len(menu) and (menu or state != "NOT_FINISHED"), "invalid public menu")

    frames = receipt["frame"]
    require(isinstance(frames, list) and frames and frames[0] and frames[0][0], "empty public frame")
    height, width = len(frames[0]), len(frames[0][0])
    pixels = bytearray()
    for frame in frames:
        require(isinstance(frame, list) and len(frame) == height, "inconsistent frame height")
        for scanline in frame:
            require(isinstance(scanline, list) and len(scanline) == width
                    and all(type(pixel) is int for pixel in scanline), "invalid frame row")
            pixels.extend(scanline)  # Enforces 0..255 without silently wrapping pixel values.
    current = (state, level, height, width)
    continuous = (1 <= action <= 6 and not receipt["full_reset"]
                  and state == "NOT_FINISHED" and current == previous)
    return current, menu, int(continuous), pixels.hex()


def stream_capture(path, *, levels=False):
    name = path.name.removesuffix(".jsonl.gz")
    require(name and name.split() == [name], "invalid capture name")
    number = 0
    previous = None
    menu = []
    expected = "reset"
    allow_window = False
    with gzip.open(path, "rb") as records:
        for line_number, line in enumerate(records, start=1):
            try:
                event = json.loads(line)
                kind, index, value = event["kind"], event["number"], event["value"]
                require(type(index) is int and isinstance(value, dict), "invalid event")
                if kind == "window":
                    require(allow_window and index == number, "misplaced diagnostic window")
                    allow_window = False
                    continue
                allow_window = False
                require(kind == expected, f"expected {expected}, got {kind}")
                require(index == number + int(kind == "dispatch"), "event number mismatch")
                if kind == "reset":
                    require(value["initial"] is (previous is None), "reset origin mismatch")
                    if previous is None:
                        print("reset", name)
                    command = (0, -1, -1)
                    expected = "receipt"
                elif kind == "dispatch":
                    number = index
                    command = command_from_dispatch(value, menu)
                    print("command", *command)
                    expected = "receipt"
                elif kind == "receipt":
                    previous, menu, aligned, pixels = observation(value, command, previous)
                    state, _, height, width = previous
                    expected = "settlement"
                elif kind == "settlement":
                    # Validate the envelope only. The recorded forecast, outcome
                    # and continuous flag have no influence on the generated input.
                    print("observe", number, aligned, height, width, *([previous[1]] if levels else []), pixels)
                    expected = {"NOT_FINISHED": "dispatch", "GAME_OVER": "reset", "WIN": "end"}[state]
                    allow_window = command[0] != 0
            except (ValueError, KeyError, IndexError, TypeError, OverflowError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
    require(previous is not None and expected not in ("receipt", "settlement"),
            f"{path}: incomplete capture")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--levels", action="store_true", help="Include the observed level before frame bytes")
    options = parser.parse_args()
    root = options.capture
    paths = sorted(root.glob("*.jsonl.gz"))
    require(paths, f"{root}: no public captures")
    for path in paths:
        stream_capture(path, levels=options.levels)


if __name__ == "__main__":
    main()
