from __future__ import annotations

import argparse

from agent.loop import run_agent


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the historical pricing agent a question.")
    parser.add_argument("question")
    args = parser.parse_args()
    answer = run_agent(args.question)
    if answer.refused:
        print(f"Refused: {answer.refusal_reason or answer.text}")
    else:
        print(f"{answer.value} {answer.currency or ''} at {answer.observed_at}")
        for caveat in answer.caveats:
            print(f"Caveat: {caveat}")


if __name__ == "__main__":
    main()
