#!/usr/bin/env python3
"""Single-account CTM target association helper. Python 3, macOS/Linux."""
import argparse
import base64
import binascii
import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ORIGIN = "https://api.calltrackingmetrics.com"
CONFIG = Path.home() / ".config" / "ctm-target-numbers" / "config.json"


class Problem(Exception):
    pass


def validate_config(value):
    if not isinstance(value, dict):
        raise Problem("Configuration must be an object. Run setup again.")
    if not re.fullmatch(r"[1-9][0-9]*", str(value.get("account_id", ""))):
        raise Problem("Configuration has an invalid account ID.")
    if value.get("region") not in ("US", "CA", "E164"):
        raise Problem("Configuration region must be US, CA, or E164.")
    if "authorization" in value:
        if "api_key" in value or "api_secret" in value:
            raise Problem("Provide either Basic authorization or a key/secret pair, not both.")
        header = value["authorization"]
        if not isinstance(header, str) or not re.fullmatch(r"Basic [A-Za-z0-9+/]+={0,2}", header):
            raise Problem("Authorization must be a complete Basic header without whitespace or newlines in its token.")
        try:
            decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
            key, separator, secret = decoded.partition(":")
            if not separator or not key or not secret or any(c.isspace() for c in decoded):
                raise ValueError()
        except (ValueError, UnicodeError, binascii.Error):
            raise Problem("Basic authorization must encode a nonempty API key:secret pair.") from None
        return value
    for field in ("api_key", "api_secret"):
        item = value.get(field)
        if not isinstance(item, str) or not item or any(c.isspace() for c in item):
            raise Problem("Configuration needs a nonempty API key and API secret without whitespace.")
    if ":" in value["api_key"]:
        raise Problem("Use the API key field, not an encoded Basic header or key:secret pair.")
    return value


def load_environment(environ=None):
    """Read only the explicitly documented variables; never persist or fall back."""
    env = os.environ if environ is None else environ
    value = {"account_id": env.get("CTM_ACCOUNT_ID"), "region": env.get("CTM_REGION")}
    if "CTM_AUTHORIZATION" in env:
        value["authorization"] = env["CTM_AUTHORIZATION"]
    if "CTM_API_KEY" in env:
        value["api_key"] = env["CTM_API_KEY"]
    if "CTM_API_SECRET" in env:
        value["api_secret"] = env["CTM_API_SECRET"]
    return validate_config(value)


def load_credentials(source):
    if source == "env":
        return load_environment()
    if source == "file":
        return load_config()
    raise Problem("Unknown credential source.")


def load_config(path=CONFIG):
    if os.name != "posix":
        raise Problem("This helper supports macOS/Linux file permissions only.")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise Problem("CTM is not configured. Run the setup command in your terminal.") from None
    except OSError:
        raise Problem("Cannot open the CTM configuration securely; check file access.") from None
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Problem("Configuration must be a regular file owned by you with mode 600.")
        try:
            value = json.load(stream)
        except (ValueError, UnicodeError):
            raise Problem("Invalid CTM configuration JSON. Run setup again.") from None
    return validate_config(value)


def save_config(value, path=CONFIG):
    validate_config(value)
    if os.name != "posix":
        raise Problem("This helper supports macOS/Linux file permissions only.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid():
        raise Problem("Configuration directory must be owned by you and not a symlink.")
    os.chmod(path.parent, 0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".setup-")
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream)
            stream.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def setup(args):
    if not sys.stdin.isatty():
        raise Problem("Run setup yourself in an interactive terminal; do not paste secrets into chat.")
    if CONFIG.exists() and input("Replace the existing CTM configuration? [y/N] ").lower() != "y":
        raise Problem("Setup cancelled; existing configuration retained.")
    value = {
        "account_id": args.account_id,
        "region": args.region,
        "api_key": getpass.getpass("CTM API key (hidden): "),
        "api_secret": getpass.getpass("CTM API secret (hidden): "),
    }
    save_config(value)
    return {"status": "configured", "account_id": args.account_id,
            "region": args.region, "credentials": "not displayed", "api_verified": False}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, config, expected_account=None):
        self.config = validate_config(config)
        self.account = str(config["account_id"])
        if expected_account is not None and str(expected_account) != self.account:
            raise Problem("Requested account differs from configured account. No API request was made.")
        self.base = ORIGIN + "/api/v1/accounts/" + self.account
        if "authorization" in config:
            self.authorization = config["authorization"]
        else:
            token = base64.b64encode((config["api_key"] + ":" + config["api_secret"]).encode()).decode()
            self.authorization = "Basic " + token
        self.opener = urllib.request.build_opener(NoRedirect())

    def safe_url(self, url, expected_path=None):
        p = urllib.parse.urlsplit(url)
        if (p.scheme != "https" or p.netloc != "api.calltrackingmetrics.com" or
                p.fragment or not p.path.startswith("/api/v1/accounts/" + self.account + "/")):
            raise Problem("Rejected an unexpected API URL. No credentials sent.")
        if expected_path and p.path.removesuffix(".json") != expected_path.removesuffix(".json"):
            raise Problem("Pagination changed the account or collection path.")
        return url

    def request(self, url, method="GET"):
        self.safe_url(url)
        headers = {"Authorization": self.authorization, "Accept": "application/json"}
        if method == "POST":
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, headers=headers, method=method,
                                     data=b"" if method == "POST" else None)
        try:
            with self.opener.open(req, timeout=60) as response:
                body = json.load(response)
        except urllib.error.HTTPError as error:
            raise Problem("CTM returned HTTP " + str(error.code) + "; no automatic retry was made.") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise Problem("CTM connection failed or timed out; no automatic retry was made.") from None
        except (ValueError, UnicodeError):
            raise Problem("CTM returned invalid JSON.") from None
        if not isinstance(body, dict):
            raise Problem("CTM returned an unexpected response shape.")
        if isinstance(body.get("status"), str) and body["status"].lower().startswith(("error", "fail")):
            raise Problem("CTM reported an application error.")
        return body

    def list_numbers(self, collection):
        url = self.base + "/" + collection + "?page=1&per_page=100"
        expected = urllib.parse.urlsplit(url).path
        seen, records = set(), {}
        while url:
            self.safe_url(url, expected)
            if url in seen or len(seen) >= 10000:
                raise Problem("Pagination repeated or exceeded the safety limit; inventory incomplete.")
            seen.add(url)
            data = self.request(url)
            if not isinstance(data.get("numbers"), list) or "next_page" not in data:
                raise Problem("Inventory response lacks numbers or pagination metadata.")
            for item in data["numbers"]:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    raise Problem("Inventory contains a malformed record.")
                records[item["id"]] = item
            nxt = data["next_page"]
            if nxt is not None and (not isinstance(nxt, str) or not nxt):
                raise Problem("Invalid next_page value.")
            url = urllib.parse.urljoin(url, nxt) if nxt else None
        return {"account_id": self.account, "region": self.config["region"], "numbers": list(records.values())}

    def detail(self, collection, number_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", number_id):
            raise Problem("Invalid API ID format.")
        body = self.request(self.base + "/" + collection + "/" + number_id)
        if body.get("id") != number_id:
            raise Problem("Detail response ID does not match the requested record.")
        return body

    def assigned(self, tracking, target_id):
        targets = tracking.get("target_numbers")
        if not isinstance(targets, list) or any(not isinstance(t, dict) or not t.get("id") for t in targets):
            raise Problem("Tracking detail lacks valid target association data.")
        return any(t["id"] == target_id for t in targets)

    def add(self, tracking_id, target_id):
        before = self.detail("numbers", tracking_id)
        self.detail("target_numbers", target_id)
        if self.assigned(before, target_id):
            return {"status": "already_assigned", "account_id": self.account}
        if before.get("active") is not True or str(before.get("status", "")).lower() in ("paused", "stopped", "released"):
            raise Problem("Tracking number is not confirmed active; no change made.")
        url = self.base + "/numbers/" + tracking_id + "/target_numbers/" + target_id + "/add"
        accepted = False
        post_error = None
        try:
            response = self.request(url, "POST")
            accepted = response.get("status") == "success"
            if not accepted:
                post_error = "CTM did not return application status success."
        except Problem as error:
            post_error = str(error)  # Sanitized diagnostic only; always read back.
        try:
            after = self.detail("numbers", tracking_id)
            present = self.assigned(after, target_id)
        except Problem:
            return {"status": "unknown_outcome", "account_id": self.account,
                    "post_error": post_error,
                    "message": "POST attempted but readback failed. Stop; do not retry blindly."}
        if present:
            return {"status": "added_verified" if accepted else "association_verified_after_uncertain_response",
                    "account_id": self.account, "tracking_id": tracking_id, "target_id": target_id,
                    "post_error": post_error}
        return {"status": "not_verified", "account_id": self.account,
                "post_error": post_error,
                "message": "POST attempted; target not present in readback. Stop and investigate."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials-source", choices=("file", "env"), default="file",
                        help="Explicit source; default file. Env never reads or writes the config file.")
    parser.add_argument("--account-id", help="Require this account to match the saved configuration")
    sub = parser.add_subparsers(dest="command", required=True)
    setup_parser = sub.add_parser("setup", help="Run yourself in a terminal; credentials are hidden")
    setup_parser.add_argument("--account-id", required=True)
    setup_parser.add_argument("--region", choices=("US", "CA", "E164"), required=True)
    sub.add_parser("check", help="Read-only credential and account-access check")
    listing = sub.add_parser("list")
    listing.add_argument("collection", choices=("numbers", "target_numbers"))
    showing = sub.add_parser("show")
    showing.add_argument("collection", choices=("numbers", "target_numbers"))
    showing.add_argument("id")
    adding = sub.add_parser("add")
    adding.add_argument("tracking_id")
    adding.add_argument("target_id")
    args = parser.parse_args()
    try:
        if args.command == "setup":
            if args.credentials_source != "file":
                raise Problem("Environment mode needs no setup. Supply variables through your existing provider and run check.")
            result = setup(args)
        else:
            client = Client(load_credentials(args.credentials_source), args.account_id)
            if args.command == "check":
                for collection in ("numbers", "target_numbers"):
                    body = client.request(client.base + "/" + collection + "?page=1&per_page=10")
                    if not isinstance(body.get("numbers"), list):
                        raise Problem("Account access check returned an unexpected response.")
                result = {"status": "ready", "account_id": client.account, "region": client.config["region"],
                          "read_access_verified": True, "write_access_verified": False}
            elif args.command == "list":
                result = client.list_numbers(args.collection)
            elif args.command == "show":
                result = client.detail(args.collection, args.id)
            else:
                result = client.add(args.tracking_id, args.target_id)
        print(json.dumps(result))
        return 1 if result.get("status") in ("unknown_outcome", "not_verified") else 0
    except Problem as error:
        print(json.dumps({"status": "blocked", "message": str(error)}))
        return 1
    except (OSError, EOFError, KeyboardInterrupt):
        print(json.dumps({"status": "blocked", "message": "Local setup or file access failed or was cancelled."}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
