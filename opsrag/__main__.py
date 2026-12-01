"""Local CLI and browser server for Ops RAG."""

import argparse
import json
from datetime import date

from .answer import Engine
from .corpus import LATEST, Corpus
from .neural import MiniLM
from .retrieval import MODES, Search
from .selector import LocalSelector, ModelError
from .web import answer_json, serve


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use the dependency-free BM25 mode.")
    parser.add_argument("--llm-url", help="Loopback chat-completions base URL, including /v1.")
    parser.add_argument("--llm-model", default="ops-local")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--as-of", type=date.fromisoformat, default=LATEST)
    ask.add_argument("--mode", choices=MODES)
    web = commands.add_parser("serve")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    corpus = Corpus.load()
    try:
        selector = LocalSelector(args.llm_url, args.llm_model) if args.llm_url else None
    except ValueError as error:
        parser.error(str(error))
    engine = Engine(Search(corpus, None if args.offline else MiniLM(corpus)), selector)
    if args.command == "serve":
        serve(engine, args.host, args.port)
    else:
        mode = args.mode or engine.default_mode
        try:
            result = engine.ask(args.question, args.as_of, mode)
        except (ValueError, ModelError) as error:
            parser.error(str(error))
        print(json.dumps(answer_json(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
