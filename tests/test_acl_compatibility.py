import pathlib
import unittest

from source_graph import parse_file


class ACLCompatibility(unittest.TestCase):

    def parse(self, model="model_id:id",
              group="group_id:id", perm="1",
              extra=""):

        header = (
            f"id,name,{model},{group},"
            "perm_read,perm_write,"
            "perm_create,perm_unlink"
            + extra
        )

        row = (
            "access_test,Test,model_test,"
            f"base.group_user,{perm},0,0,0"
        )

        return list(parse_file(
            pathlib.Path("ir.model.access.csv"),
            (header + "\n" + row + "\n").encode(),
            "fixture",
        ))

    def test_canonical(self):
        self.assertEqual(len(self.parse()), 1)

    def test_slash_alias(self):
        self.assertEqual(
            self.parse(),
            self.parse("model_id/id", "group_id/id"),
        )

    def test_mixed_alias(self):
        self.assertEqual(
            self.parse(),
            self.parse("model_id/id", "group_id:id"),
        )

    def test_ambiguous(self):
        with self.assertRaises(ValueError):
            self.parse(extra=",model_id/id")

    def test_missing(self):
        with self.assertRaises(ValueError):
            self.parse(model="unsupported")

    def test_invalid_permission(self):
        with self.assertRaises(ValueError):
            self.parse(perm="2")

    def test_empty_group(self):
        data = (
            "id,name,model_id/id,group_id/id,"
            "perm_read,perm_write,"
            "perm_create,perm_unlink\n"
            "access_test,Test,model_test,,1,0,0,0\n"
        )

        rows = list(parse_file(
            pathlib.Path("ir.model.access.csv"),
            data.encode(),
            "fixture",
        ))

        self.assertEqual(rows[0][3]["group_id:id"], "")


if __name__ == "__main__":
    unittest.main()
