"""Build/grade exact original synthetic blinded Audio Decisions listening rater."""

import argparse
import json
from pathlib import Path

from imperium.pilot import audio_decisions_raters as rater

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / ".vance/phone-listening-source"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("build")
    grade = sub.add_parser("grade")
    grade.add_argument("--ratings", type=Path, nargs="+", required=True)
    grade.add_argument("--source", required=True, choices=("human-self-report", "fixture"))
    args = p.parse_args()
    try:
        page = rater.build_page(BUNDLE)
        if args.mode == "build":
            manifest = rater.verified_manifest(BUNDLE)
            print(
                json.dumps(
                    {
                        "page": str(page),
                        "blinded_pairs": len(manifest.pairs),
                        "human_ratings": 0,
                        "live_provider_calls": 0,
                        "spend": 0,
                    },
                    indent=2,
                )
            )
        else:
            panel = rater.import_ratings(
                rater.verified_manifest(BUNDLE), rater.read_documents(args.ratings), source=args.source
            )
            print(json.dumps(rater.summarize(panel), indent=2))
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Local blinded rating source or import unavailable/changed. No data sent.") from None


if __name__ == "__main__":
    main()
