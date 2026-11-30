"""Launch the selected checkout's computation worker with the configured native interpreter."""
from pathlib import Path
import sys


def main():
    package = Path(__file__).resolve().parent
    sys.path.insert(0, str(package.parent))
    from tddesc_compute import worker

    if Path(worker.__file__).resolve() != package / "worker.py":
        raise RuntimeError("The computation worker belongs to a different checkout")
    worker.main()


if __name__ == "__main__":
    main()
