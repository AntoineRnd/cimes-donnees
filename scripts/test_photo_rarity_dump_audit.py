import unittest
from photo_rarity_dump_audit import parse_insert,decode_site,scan,checksum_entry,PREFIX
SCHEMA=[b"CREATE TABLE \x60wb_items_per_site\x60 (\n",b"  \x60ips_row_id\x60 bigint,\n",b"  \x60ips_item_id\x60 int,\n",b"  \x60ips_site_id\x60 varbinary(32),\n",b"  \x60ips_site_page\x60 varbinary(310)\n",b");\n"]
class DumpAuditTests(unittest.TestCase):
    def test_sql_quotes_and_delimiters(self):
        line=PREFIX+rb"(1,42,'frwiki','L\'Abbaye, (ancienne)'),(2,42,'enwiki','Abbey \\ place'),(3,43,0x646577696b69,0x4142);"+b"\n"
        self.assertEqual(list(parse_insert(line)),[(42,b"'frwiki'"),(42,b"'enwiki'"),(43,b"0x646577696b69")])
        self.assertEqual(decode_site(b"0x646577696b69"),"dewiki")
    def test_insert_variants(self):
        for prefix in (b"INSERT INTO \x60wb_items_per_site\x60 VALUES",b"INSERT INTO wb_items_per_site VALUES ",b" INSERT IGNORE INTO \x60wb_items_per_site\x60 VALUES ",b"INSERT INTO \x60wb_items_per_site\x60 (\x60ips_row_id\x60,\x60ips_item_id\x60,\x60ips_site_id\x60,\x60ips_site_page\x60) VALUES "):
            self.assertEqual(list(parse_insert(prefix+b"(1, 42, _binary 'frwiki', _binary 'A');\n")),[(42,b"_binary 'frwiki'")])
        self.assertEqual(decode_site(b"_binary 'frwiki'"),"frwiki")
        with self.assertRaises(ValueError):list(parse_insert(b"INSERT INTO other VALUES (1,42,'frwiki','A');"))
    def test_actual_preflight_requires_three_inserts(self):
        lines=SCHEMA+[PREFIX+b"(1,42,'frwiki','A');\n",PREFIX+b"(2,42,'enwiki','A');\n",PREFIX+b"(3,42,'cebwiki','A');\n"]
        self.assertEqual(scan(lines,{42},preflight=True)[1],3)
    def test_actual_multiline_dump_format(self):
        lines=SCHEMA+[b"INSERT INTO \x60wb_items_per_site\x60 VALUES\n",b"(1,42,'frwiki','A'),\n",b"(2,42,'cebwiki','A'),\n",b"(3,43,'enwiki','B');\n",b"-- Dump completed on 2026-12-04\n"]
        found,n=scan(lines,{42,43})
        self.assertEqual(n,3)
        self.assertEqual(dict(found),{42:{"frwiki","cebwiki"},43:{"enwiki"}})
    def test_tuple_and_separator_split_across_lines(self):
        lines=SCHEMA+[b"INSERT INTO \x60wb_items_per_site\x60 VALUES\n",b"(1,42,\n",b"'frwiki','L\\'Abbaye')\n",b",\n",b"(2,42,0x646577696b69,'B')\n",b";\n",b"-- Dump completed on 2026-12-04\n"]
        found,n=scan(lines,{42})
        self.assertEqual(n,2)
        self.assertEqual(found[42],{"frwiki","dewiki"})
    def test_truncated_multiline_insert_is_not_success(self):
        with self.assertRaises(ValueError):
            scan(SCHEMA+[b"INSERT INTO \x60wb_items_per_site\x60 VALUES\n",b"(1,42,'frwiki','A'),\n"],{42})
    def test_scoped_scan(self):
        lines=SCHEMA+[PREFIX+b"(1,42,'frwiki','A'),(2,42,'cebwiki','A'),(3,43,'enwiki','B');\n",b"-- Dump completed on 2026-12-04\n"]
        found,n=scan(lines,{42,44})
        self.assertEqual(n,3)
        self.assertEqual(dict(found),{42:{"frwiki","cebwiki"}})
        self.assertNotIn(44,found)
    def test_incomplete_or_wrong_schema(self):
        with self.assertRaises(ValueError):scan(SCHEMA+[PREFIX+b"(1,42,'frwiki','A');\n"],{42})
        with self.assertRaises(ValueError):scan(SCHEMA[:-2]+[PREFIX+b"(1,42,'frwiki','A');\n",b"-- Dump completed on 2026-12-04\n"],{42})
        with self.assertRaises(ValueError):list(parse_insert(PREFIX+b"(1,42,'frwiki','A'),BAD;\n"))
    def test_manifest(self):
        md5="a"*32
        self.assertEqual(checksum_entry(md5+"  wikidatawiki-20261201-wb_items_per_site.sql.gz\n"),(md5,"wikidatawiki-20261201-wb_items_per_site.sql.gz","20261201"))
        with self.assertRaises(ValueError):checksum_entry("")
if __name__=="__main__":unittest.main()
