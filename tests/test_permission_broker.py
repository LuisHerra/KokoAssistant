import unittest
from koko.security.permissions import PermissionBroker, PermissionLevel

class TestPermissionBroker(unittest.TestCase):
    def setUp(self):
        self.policies = {
            "volume_control": PermissionLevel.READ_ONLY,
            "dangerous_cmd": PermissionLevel.CONFIRM,
            "shutdown": PermissionLevel.ELEVATED,
        }

    def test_confirm_tool_with_callback_denied(self):
        # When callback returns False, confirm tool is denied
        broker = PermissionBroker(policies=self.policies, on_confirm_prompt=lambda req: False)
        self.assertFalse(broker.check_permission("dangerous_cmd", {}))

    def test_confirm_tool_with_callback_approved(self):
        # When callback returns True, confirm tool is approved
        broker = PermissionBroker(policies=self.policies, on_confirm_prompt=lambda req: True)
        self.assertTrue(broker.check_permission("dangerous_cmd", {}))

    def test_read_only_tool_allowed(self):
        broker = PermissionBroker(policies=self.policies)
        self.assertTrue(broker.check_permission("volume_control", {}))

    def test_elevation_action(self):
        broker = PermissionBroker(policies=self.policies, voice_auth_enabled=True)
        # Denied initially without pre-granted elevation
        self.assertFalse(broker.check_permission("shutdown", {}, action="shutdown"))
        # Elevated for specific action
        broker.elevate_for_action("shutdown", ttl=10.0)
        self.assertTrue(broker.is_elevated_for("shutdown"))
        self.assertTrue(broker.check_permission("shutdown", {}, action="shutdown"))

if __name__ == "__main__":
    unittest.main()
