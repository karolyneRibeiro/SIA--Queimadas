import unittest
from unittest.mock import MagicMock, patch

from app.device_directory import commercial_model, fetch_cloud_devices, merge_cloud_devices


class DeviceDirectoryTests(unittest.TestCase):
    def test_new_installation_and_token_renewal_keep_local_labels(self):
        remote = [{"uid": "firebase-uid-123", "token": "token-a", "model": "Android X",
                   "version_name": "1.1.7", "version_code": "7", "last_seen": "hoje"}]
        merged, added = merge_cloud_devices([], remote)
        self.assertEqual(added, 1)
        self.assertEqual(merged[0]["id"], "AUTO-firebase-u")
        merged[0]["name"] = "Celular da equipe"
        merged[0]["group"] = "Brigada"
        renewed, added = merge_cloud_devices(merged, [{**remote[0], "token": "token-b"}])
        self.assertEqual(added, 0)
        self.assertEqual(renewed[0]["name"], "Celular da equipe")
        self.assertEqual(renewed[0]["group"], "Brigada")
        self.assertEqual(renewed[0]["token"], "token-b")
        self.assertEqual(renewed[0]["model"], "Android X")
        self.assertEqual(renewed[0]["version_name"], "1.1.7")
        self.assertEqual(renewed[0]["version_code"], "7")

    def test_existing_manual_registration_is_not_duplicated(self):
        local = [{"id": "CEL-01", "name": "Um", "profile": "populacao", "group": "Centro", "token": "same"}]
        merged, added = merge_cloud_devices(local, [{"uid": "uid-01", "token": "same", "model": "Android"}])
        self.assertEqual(added, 0)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["cloud_uid"], "uid-01")

    def test_cloud_revocation_overrides_local_opt_in(self):
        local = [{"id": "CEL-01", "name": "Um", "profile": "populacao",
                  "group": "Centro", "token": "same", "cloud_uid": "uid-01",
                  "auto_alert_opt_in": "true"}]
        for remote_value in ("false", None):
            remote = {"uid": "uid-01", "token": "same", "model": "Android"}
            if remote_value is not None:
                remote["auto_alert_opt_in"] = remote_value
            merged, _ = merge_cloud_devices(local, [remote])
            self.assertEqual(merged[0]["auto_alert_opt_in"], "false")

    def test_commercial_names_for_registered_phones(self):
        self.assertEqual(commercial_model({"model": "CPH2695"}), "OPPO A5 Pro 5G")
        self.assertEqual(commercial_model({"model": "SM-S711B"}), "Samsung Galaxy S23 FE")
        self.assertEqual(commercial_model({"model": "SM-G965F"}), "Samsung Galaxy S9+")
        self.assertEqual(commercial_model({"model": "Pixel 8", "manufacturer": "Google"}), "Google Pixel 8")

    @patch("app.device_directory.firestore.client")
    @patch("app.device_directory.init_firebase", return_value=True)
    def test_cloud_reader_skips_records_without_token(self, _init, client):
        valid = MagicMock(id="uid-01")
        valid.id = "uid-01"
        valid.to_dict.return_value = {"fcmToken": "token", "model": "CPH2695",
                                      "versionName": "1.1.7", "versionCode": 7,
                                      "lastLocation": {"latitude": -23.5, "longitude": -46.6,
                                                       "accuracyMeters": 20, "capturedAtMs": 1760000000000}}
        empty = MagicMock(id="uid-02")
        empty.to_dict.return_value = {"model": "Android"}
        client.return_value.collection.return_value.stream.return_value = [valid, empty]
        records = fetch_cloud_devices()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["model"], "CPH2695")
        self.assertEqual(records[0]["version_name"], "1.1.7")
        self.assertEqual(records[0]["version_code"], "7")
        self.assertEqual(records[0]["latitude"], "-23.5")
        self.assertEqual(records[0]["longitude"], "-46.6")
        self.assertEqual(records[0]["auto_alert_opt_in"], "false")
        merged, _ = merge_cloud_devices([], records)
        self.assertEqual(merged[0]["location_accuracy_meters"], "20")
        self.assertTrue(merged[0]["location_captured_at"].endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
