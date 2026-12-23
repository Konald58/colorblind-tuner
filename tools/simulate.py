"""How often the test gets it wrong, measured on simulated people.

Run from the repository: python tools/simulate.py [people]
"""

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from observers import drive  # noqa: E402
from people import PROTAN, helped_by_red, unhelped  # noqa: E402

from colorblind_tuner.filters import FakeFilter  # noqa: E402
from colorblind_tuner.session import Session  # noqa: E402

PEOPLE = {
    "a filter helps": helped_by_red,
    "no filter helps": unhelped(PROTAN),
}


def recommended(person: str, fixed: bool, seed: int) -> bool:
    screen = FakeFilter()
    # The drawings do not matter to a simulated person, so they are left out.
    session = Session(screen, random.Random(seed), lambda *_: (), lambda *_: (), fixed=fixed)
    steps = drive(session, screen, PEOPLE[person], random.Random(seed + 1_000_000))
    return steps[-1].result.verdict == "recommend"


def main() -> None:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    with ProcessPoolExecutor() as pool:
        for fixed in (False, True):
            for person in PEOPLE:
                found = sum(
                    pool.map(
                        recommended,
                        [person] * count,
                        [fixed] * count,
                        range(count),
                        chunksize=20,
                    )
                )
                mode = "one strength" if fixed else "with a slider"
                print(f"{mode}, {person}: recommended in {found} of {count} runs")


if __name__ == "__main__":
    main()
