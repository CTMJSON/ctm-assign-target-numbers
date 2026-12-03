import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("ctm_api", Path(__file__).parents[1] / "scripts" / "ctm_api.py")
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def config():
    return {"account_id": "12345", "region": "US", "api_key": "fake-key", "api_secret": "fake-secret"}


class HelperTests(unittest.TestCase):
    def test_roundtrip_private_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ctm" / "config.json"
            api.save_config(config(), path)
            self.assertEqual(api.load_config(path), config())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            os.chmod(path, 0o644)
            with self.assertRaises(api.Problem):
                api.load_config(path)

    def test_account_mismatch(self):
        with self.assertRaises(api.Problem):
            api.Client(config(), "123456")

    def test_single_encoding(self):
        client = api.Client(config())
        self.assertEqual(client.authorization, "Basic ZmFrZS1rZXk6ZmFrZS1zZWNyZXQ=")

    def test_header_injection_rejected(self):
        value = config()
        value["api_secret"] = "fake\r\nInjected:yes"
        with self.assertRaises(api.Problem):
            api.Client(value)

    def test_cross_host_and_account_rejected(self):
        client = api.Client(config())
        for url in ["https://example.com/api/v1/accounts/12345/numbers", api.ORIGIN + "/api/v1/accounts/999/numbers",
                    "http://api.calltrackingmetrics.com/api/v1/accounts/12345/numbers",
                    "https://user@api.calltrackingmetrics.com/api/v1/accounts/12345/numbers"]:
            with self.assertRaises(api.Problem):
                client.safe_url(url)

    def test_mixed_pagination(self):
        client = api.Client(config())
        requests = []
        pages = [
            {"numbers": [{"id": "TPN1"}], "next_page": "/api/v1/accounts/12345/numbers?page=2"},
            {"numbers": [{"id": "TPN2"}], "next_page": client.base + "/numbers?page=3"},
            {"numbers": [{"id": "TPN3"}], "next_page": "?page=4"},
            {"numbers": [{"id": "TPN1"}, {"id": "TPN4"}], "next_page": None},
        ]
        def request(url):
            requests.append(url)
            return pages.pop(0)
        client.request = request
        result = client.list_numbers("numbers")
        self.assertEqual(len(result["numbers"]), 4)
        self.assertEqual(requests[0], client.base + "/numbers?page=1&per_page=100")
        self.assertEqual(requests[-1], client.base + "/numbers?page=4")

    def test_repeated_pagination_blocked(self):
        client = api.Client(config())
        client.request = lambda url: {"numbers": [], "next_page": url}
        with self.assertRaises(api.Problem):
            client.list_numbers("numbers")

    def test_external_pagination_blocked_before_request(self):
        client = api.Client(config())
        calls = []
        def request(url):
            calls.append(url)
            return {"numbers": [], "next_page": "https://example.com/steal"}
        client.request = request
        with self.assertRaises(api.Problem):
            client.list_numbers("numbers")
        self.assertEqual(len(calls), 1)

    def test_incomplete_metadata_blocked(self):
        client = api.Client(config())
        client.request = lambda url: {"numbers": []}
        with self.assertRaises(api.Problem):
            client.list_numbers("numbers")

    def test_already_assigned_no_post(self):
        client = api.Client(config())
        client.detail = lambda collection, identifier: {"id": identifier, "target_numbers": [{"id": "TNI1"}]}
        client.request = lambda *args: self.fail("Unexpected POST")
        self.assertEqual(client.add("TPN1", "TNI1")["status"], "already_assigned")

    def test_success_verified_and_existing_preserved(self):
        client = api.Client(config())
        reads = [{"active": True, "target_numbers": [{"id": "OLD"}]},
                 {"target_numbers": [{"id": "OLD"}, {"id": "TNI1"}]}]
        client.detail = lambda collection, identifier: reads.pop(0) if collection == "numbers" else {"id": identifier}
        writes = []
        def request(url, method):
            writes.append((url, method))
            return {"status": "success"}
        client.request = request
        self.assertEqual(client.add("TPN1", "TNI1")["status"], "added_verified")
        self.assertEqual(writes, [(client.base + "/numbers/TPN1/target_numbers/TNI1/add", "POST")])

    def test_uncertain_post_reads_back_without_retry(self):
        client = api.Client(config())
        reads = [{"active": True, "target_numbers": []}, {"target_numbers": [{"id": "TNI1"}]}]
        client.detail = lambda collection, identifier: reads.pop(0) if collection == "numbers" else {"id": identifier}
        count = []
        def request(*args):
            count.append(1)
            raise api.Problem("timeout")
        client.request = request
        self.assertEqual(client.add("TPN1", "TNI1")["status"], "association_verified_after_uncertain_response")
        self.assertEqual(len(count), 1)

    def test_readback_failure_unknown(self):
        client = api.Client(config())
        count = []
        def detail(collection, identifier):
            if collection == "target_numbers":
                return {"id": identifier}
            if count:
                raise api.Problem("read failed")
            count.append(1)
            return {"active": True, "target_numbers": []}
        client.detail = detail
        client.request = lambda *args: {"status": "success"}
        self.assertEqual(client.add("TPN1", "TNI1")["status"], "unknown_outcome")

    def test_inactive_no_post(self):
        client = api.Client(config())
        client.detail = lambda collection, identifier: {"active": False, "target_numbers": []}
        client.request = lambda *args: self.fail("Unexpected POST")
        with self.assertRaises(api.Problem):
            client.add("TPN1", "TNI1")


if __name__ == "__main__":
    unittest.main()
