# PURPOSE: Operator script that runs price sample for honeycomb.
"""PRICE-SAMPLE — read the keeper's route tokens from all price sources and write them down.

Read only. It does not sign, it does not send a transaction, and it does not
print a key. It writes one JSON line for each token and source in each round:

    {"at": "...", "round": 1, "token": "WETH", "address": "0x...",
     "source": "dexscreener", "price": 1473.8, "fresh": true,
     "cached": false, "age_s": 0.0, "error": null}

A rate limit or a failed read is a line with "error": "http_429" and
"price": null. It is never a missing round, and it never stops the run: a
source that fails still leaves its line, and the sampler still exits 0.

The token list comes from aave-keeper-base src/flash.ts, the file the keeper
reads its SWAP_PATHS from, so a measurement is on the real route rather than on
a guess. Fresh reads only: the sampler never uses the price cache, so no line is
a cached price. A cached value would make two sources look closer than they are.

Usage:
    python3 scripts/price_sample.py --out /tmp/prices.jsonl --duration 3600
    python3 scripts/price_sample.py --out /tmp/p.jsonl --duration 60 --flash /tmp/flash.ts

Then compute the bound:
    python3 scripts/price_bound.py /tmp/prices.jsonl

Architect: Vinny (Founder & CTO / vinnieboy707).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from honeycomb import prices  # noqa: E402

REPO = "vinnieboy707/aave-keeper-base"
FLASH_PATH = "src/flash.ts"
API = "https://api.github.com/repos/{repo}/contents/{path}"
TOKEN_RE = re.compile(r"^\s*([A-Za-z0-9]+):\s*'(0x[0-9a-fA-F]{40})'", re.M)
LABEL_RE = re.compile(r"label:\s*'([^']+)'")
FEE_RE = re.compile(r"\s+\d+(?:\.\d+)?%\s*$")

DEFAULT_ROUNDS_GAP = 20.0


class SampleRefused(RuntimeError):
    """The sampler cannot start. A source failure is not this: that is a line."""


def route_tokens(source_text: str) -> List[Dict[str, str]]:
    """The token names in the path labels, with their addresses, in path order."""
    tokens = {name: address for name, address in TOKEN_RE.findall(source_text)}
    ordered: List[str] = []
    for label in LABEL_RE.findall(source_text):
        # Both label shapes the keeper uses are handled:
        #   'WETH \u2192 USDC, 0.05%'              (fee after the comma)
        #   'tBTC \u2192 cbBTC 0.01% \u2192 USDC 0.05%'  (fee after each token)
        head = label.split(",")[0]
        for part in head.split("\u2192"):
            name = FEE_RE.sub("", part).strip()
            if name and name not in ordered:
                ordered.append(name)
    if not ordered:
        raise SampleRefused("no path label in the keeper source")
    unknown = [name for name in ordered if name not in tokens]
    if unknown:
        raise SampleRefused("the keeper has a path with a token it does not define: " +
                            ", ".join(unknown))
    return [{"token": name, "address": tokens[name]} for name in ordered]


def fetch_flash(repo: str = REPO, path: str = FLASH_PATH,
                timeout: float = 20.0) -> str:
    """Read the keeper source over the GitHub API. A key, if present, stays here."""
    url = API.format(repo=repo, path=path)
    headers = {"accept": "application/vnd.github+json",
               "user-agent": "honeycomb-price-sample/1.0"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        # Sent, never printed, never written to the output file.
        headers["authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            body = json.loads(reply.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise SampleRefused("cannot read {}/{}: http_{}".format(repo, path, error.code))
    except (urllib.error.URLError, ValueError, OSError) as error:
        raise SampleRefused("cannot read {}/{}: {}".format(repo, path, error))
    if not isinstance(body, dict) or "content" not in body:
        raise SampleRefused("{}/{} has no file content".format(repo, path))
    return base64.b64decode(body["content"]).decode("utf-8")


def read_one(reader: Callable[[str, str, float], Dict[str, Any]], address: str,
             timeout: float) -> Dict[str, Any]:
    """One fresh read. A failure is a value, never an exception out of here."""
    try:
        answer = reader(address, "base", timeout)
        price = float(answer.get("price") or 0)
        if price <= 0:
            return {"price": None, "fresh": False, "cached": False, "age_s": 0.0,
                    "error": "no_price"}
        return {"price": price, "fresh": True, "cached": False, "age_s": 0.0,
                "error": None}
    except Exception as error:  # noqa: BLE001 - a failed read is a reading
        return {"price": None, "fresh": False, "cached": False, "age_s": 0.0,
                "error": str(getattr(error, "code", type(error).__name__))}


def sample(out_path: str, duration: float, gap: float = DEFAULT_ROUNDS_GAP,
           tokens: Optional[List[Dict[str, str]]] = None,
           readers: Optional[Dict[str, Callable[..., Dict[str, Any]]]] = None,
           rounds: Optional[int] = None, timeout: float = 20.0,
           clock: Callable[[], float] = time.time,
           sleep: Callable[[float], None] = time.sleep,
           echo: Callable[[str], None] = print) -> int:
    """Write lines until the duration is used up. Returns an exit code: 0 or 2."""
    if not tokens:
        raise SampleRefused("no token to sample")
    table = dict(prices.READERS)
    table.update(readers or {})
    started = clock()
    rounds_done = 0
    with open(out_path, "w", encoding="utf-8") as handle:
        while True:
            rounds_done += 1
            for entry in tokens:
                for name in table:
                    got = read_one(table[name], entry["address"], timeout)
                    handle.write(json.dumps({
                        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(clock())),
                        "round": rounds_done,
                        "token": entry["token"],
                        "address": entry["address"],
                        "source": name,
                        "price": got["price"],
                        "fresh": got["fresh"],
                        "cached": got["cached"],
                        "age_s": got["age_s"],
                        "error": got["error"],
                    }) + "\n")
            handle.flush()
            echo("round {}: {} tokens, {} sources, {:.0f}s of {:.0f}s".format(
                rounds_done, len(tokens), len(table), clock() - started, duration))
            if rounds is not None and rounds_done >= int(rounds):
                break
            if clock() - started + gap >= duration:
                break
            sleep(gap)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="sample the price sources over the keeper's route tokens")
    parser.add_argument("--out", required=True, help="file to write, one JSON line per read")
    parser.add_argument("--duration", type=float, required=True,
                        help="seconds to keep sampling, for example 3600")
    parser.add_argument("--gap", type=float, default=DEFAULT_ROUNDS_GAP,
                        help="seconds between rounds (default 20)")
    parser.add_argument("--timeout", type=float, default=20.0, help="seconds per read")
    parser.add_argument("--rounds", type=int, default=None,
                        help="stop after this many rounds, for a short run")
    parser.add_argument("--repo", default=REPO, help="keeper repo (default %s)" % REPO)
    parser.add_argument("--flash", default=None,
                        help="a local copy of src/flash.ts instead of the GitHub API")
    args = parser.parse_args(argv)

    if args.duration <= 0:
        print("price_sample: --duration must be more than 0", file=sys.stderr)
        return 2
    try:
        if args.flash:
            with open(args.flash, "r", encoding="utf-8") as handle:
                text = handle.read()
        else:
            text = fetch_flash(args.repo, FLASH_PATH, args.timeout)
        tokens = route_tokens(text)
        print("{} tokens from {}: {}".format(
            len(tokens), args.flash or "{}/{}".format(args.repo, FLASH_PATH),
            ", ".join(entry["token"] for entry in tokens)))
    except (SampleRefused, OSError) as error:
        print("price_sample: {}".format(error), file=sys.stderr)
        return 2

    return sample(args.out, args.duration, args.gap, tokens=tokens,
                  rounds=args.rounds, timeout=args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
