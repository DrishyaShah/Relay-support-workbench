"""Explicit Relay-only index construction. Network is opt-in on the first build."""
import argparse
import json
from src.relay.retrieval import build_index

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download-model', action='store_true', help='Allow downloading the public MiniLM model if uncached')
    args = parser.parse_args()
    print(json.dumps(build_index(allow_download=args.download_model), indent=2))
