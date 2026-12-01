import unittest
from firestore_permissions import *

class PermissionTests(unittest.TestCase):
    def test_creation_matrix(self):
        expected={FOUNDER:{CHEF,ULTRA,MASTER},CHEF:{ULTRA,MASTER},ULTRA:{MASTER},MASTER:set()}
        for actor in ROLES:
            for target in ROLES:
                self.assertEqual(can_create_panel(actor,target),target in expected[actor])
    def test_management_scope(self):
        self.assertTrue(can_manage_panel("root",FOUNDER,"chef",CHEF,["root"]))
        self.assertTrue(can_manage_panel("chef",CHEF,"master",MASTER,["ultra","chef","root"]))
        self.assertFalse(can_manage_panel("chef",CHEF,"other",MASTER,["otherchef","root"]))
        self.assertFalse(can_manage_panel("chef",CHEF,"root",FOUNDER,[]))
        self.assertFalse(can_manage_panel("chef",CHEF,"chef2",CHEF,["root"]))
        self.assertFalse(can_manage_panel("root",FOUNDER,"root",FOUNDER,[]))
        self.assertFalse(can_manage_panel("master",MASTER,"other",MASTER,["master"]))

    def test_founder_only_capabilities(self):
        for capability in FOUNDER_ONLY:
            self.assertTrue(has_founder_capability(FOUNDER,capability))
            for role in (CHEF,ULTRA,MASTER,"unknown",None):
                self.assertFalse(has_founder_capability(role,capability))
                with self.assertRaises(PermissionError):
                    require_founder_capability(role,capability)
        self.assertFalse(has_founder_capability(FOUNDER,"unknown"))

    def test_commercial_credit_and_visibility(self):
        self.assertTrue(has_intrinsic_unlimited_credits(CHEF))
        self.assertTrue(has_intrinsic_unlimited_credits(FOUNDER))
        self.assertFalse(has_intrinsic_unlimited_credits(ULTRA))
        self.assertTrue(can_issue_unlimited_to("chef",CHEF,"ultra",ULTRA,["chef","root"]))
        self.assertFalse(can_issue_unlimited_to("chef",CHEF,"other",ULTRA,["otherchef","root"]))
        for role in ROLES:
            self.assertTrue(can_view_network("me",role,"me",[]))
        self.assertTrue(can_view_network("chef",CHEF,"master",["ultra","chef","root"]))
        self.assertFalse(can_view_network("chef",CHEF,"master",["otherchef","root"]))
        self.assertFalse(can_view_network("master",MASTER,"other",["root"]))
