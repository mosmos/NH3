"""Submit a test DWG processing job to the running NH API."""
import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from config import API_BASE_URL


def submit_job(base_url: str, payload: dict, timeout: int) -> int:
    url = f"{base_url.rstrip('/')}/api/process-dwg"
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read().decode("utf-8")
            status_code = response.status
    except HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        print(f"API returned HTTP {error.code}: {body}", file=sys.stderr)
        return 1
    except (URLError, TimeoutError) as error:
        print(f"Could not reach API at {url}: {error}", file=sys.stderr)
        return 1

    try:
        result = json.loads(response_body)
    except json.JSONDecodeError:
        print(f"API returned invalid JSON (HTTP {status_code}): {response_body}", file=sys.stderr)
        return 1

    if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
        print(f"API returned an unexpected response (HTTP {status_code}): {response_body}", file=sys.stderr)
        return 1

    print(f"HTTP {status_code}")
    print(json.dumps(result, indent=2))
    return 0 if result["success"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=API_BASE_URL, help="API base URL")
    parser.add_argument("--id-hesder", default="102030")
    parser.add_argument("--k-sug-mapa", type=int, choices=(0, 1, 2), default=2)
    parser.add_argument("--dwg-file-name", default="80117.dwg")
    parser.add_argument("--mishtamesh")
    parser.add_argument("--timeout", type=int, default=1800, help="Request timeout in seconds")
    args = parser.parse_args(argv)

    payload = {
        "id_hesder": args.id_hesder,
        "k_sug_mapa": args.k_sug_mapa,
        "dwg_file_name": args.dwg_file_name,
    }
    if args.mishtamesh:
        payload["mishtamesh"] = args.mishtamesh

    print(f"Submitting job to {args.base_url.rstrip('/')}/api/process-dwg")
    print(
        f"id_hesder={args.id_hesder} k_sug_mapa={args.k_sug_mapa} "
        f"dwg_file_name={args.dwg_file_name}"
    )
    return submit_job(args.base_url, payload, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
