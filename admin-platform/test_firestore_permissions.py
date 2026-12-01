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
