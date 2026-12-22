"""Fault injection for the native count protocol. Only used by unit tests."""
import json
import subprocess
import sys


def main(binary, fault):
    if sys.argv[-1] == "--identity":
        return subprocess.call([binary, "--identity"])
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            for line in sys.stdin.buffer:
                request = json.loads(line)
                if fault == "interrupt" and request["operation"] == "count_literals":
                    break
                child.stdin.write(line)
                child.stdin.flush()
                response = child.stdout.readline()
                if not response:
                    break
                if fault == "incomplete" and request["operation"] == "capabilities":
                    answer = json.loads(response)
                    answer["value"]["operations"].remove("count_models")
                    response = json.dumps(answer).encode() + b"\n"
                if fault == "conflict" and request["operation"] == "count_literals":
                    answer = json.loads(response)
                    answer["value"]["literals"][0]["negative"]["joint"] = ["4", "1"]
                    response = json.dumps(answer).encode() + b"\n"
                sys.stdout.buffer.write(response)
                sys.stdout.buffer.flush()
        finally:
            child.stdin.close()
    return child.returncode


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
