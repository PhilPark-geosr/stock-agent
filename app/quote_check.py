"""Personal, read-only live-account probe: python -m app.quote_check 005930.KS."""
import argparse
from app.core.settings import load_environment
from app.services.quotes import get_quote_service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    args = parser.parse_args()
    load_environment()
    service = get_quote_service()
    result = service.get(("local-verification", args.symbol), args.symbol.strip().upper())
    # Deliberately emit only the application result, never provider bodies/keys/tokens.
    print(result.model_dump_json(indent=2))
    return 0 if result.refresh_state == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
