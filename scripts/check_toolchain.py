"""Verify the configured native toolchain and build the locked Rust workspace."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

if sys.version_info < (3, 11):
    raise SystemExit("Invoke this command with the configured native Python 3.12.9")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/src"))
from tddesc_tools.native_build import cargo_target
from tddesc_tools.toolchain import load_runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    runtime = load_runtime(ROOT, args.config)
    env = {**os.environ, "RUSTC": runtime["rustc"]["executable"], "RUSTUP_AUTO_INSTALL": "0",
           "CARGO_TARGET_DIR": str(cargo_target(ROOT))}
    subprocess.run([runtime["cargo"]["executable"], "check", "--locked", "--workspace"],
                   cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
