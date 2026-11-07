"""Where things live. The website works in two layouts:

    RedSilence/website/   (inside the team's repo: the environment is the parent folder)
    <project>/RedSilence/ (the repo cloned next to the website)
"""
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]


def find_repo() -> Path:
    for cand in (SITE.parent, SITE / "RedSilence"):
        if (cand / "mars_swarm").is_dir():
            return cand
    return SITE / "RedSilence"


REPO = find_repo()
