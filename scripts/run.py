"""Launch the native task runner from this checkout."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    sys.path[:0] = [str(ROOT / "python/src"), str(ROOT)]
    if len(sys.argv) > 1 and sys.argv[1] == "public-run":
        from tddesc_tools.public_run import main as public_main

        del sys.argv[1]
        return public_main()
    from tddesc_tools.run import main as task_main

    return task_main(root=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
