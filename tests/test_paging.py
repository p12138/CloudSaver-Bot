import unittest

from csw.paging import (PAGE_SIZE, DIR_PAGE_SIZE, directory_page_entries, directory_total_pages,
                        note_for, page_entries, page_hint, parse_page_command, total_pages)


class PagingTests(unittest.TestCase):
    def test_total_pages(self):
        self.assertEqual(PAGE_SIZE, 6)
        self.assertEqual(total_pages(0), 1)
        self.assertEqual(total_pages(6), 1)
        self.assertEqual(total_pages(7), 2)
        self.assertEqual(total_pages(18), 3)

    def test_directory_paging_and_global_indices(self):
        self.assertEqual(DIR_PAGE_SIZE, 30)
        self.assertEqual(directory_total_pages(143), 5)
        self.assertEqual(directory_total_pages(0), 1)
        entries = list(range(143))
        second = directory_page_entries(entries, 1)
        self.assertEqual(len(second), 30)
        self.assertEqual(second[0], 30)  # displayed as global index 31
        self.assertEqual(second[-1], 59)
        self.assertEqual(directory_page_entries(entries, 4), list(range(120, 143)))

    def test_page_entries_and_out_of_range(self):
        entries = list(range(14))
        self.assertEqual(page_entries(entries, 0), list(range(6)))
        self.assertEqual(page_entries(entries, 1), list(range(6, 12)))
        self.assertEqual(page_entries(entries, 2), [12, 13])
        self.assertEqual(page_entries(entries, 3), [])
        self.assertEqual(page_entries(entries, -1), [])

    def test_parse_page_commands(self):
        cases = {
            "下一页": ("next", 1), "下页": ("next", 1), "翻页": ("next", 1),
            "继续": ("next", 1), "上一页": ("prev", 1), "上页": ("prev", 1),
            "第3页": ("abs", 3), "第 3 页": ("abs", 3), "  第 12 页  ": ("abs", 12),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_page_command(text), expected)
        self.assertIsNone(parse_page_command("第 123 页"))
        self.assertIsNone(parse_page_command("下一页吧"))

    def test_note_for_page_positions(self):
        self.assertEqual(note_for(1, 1), "回复序号保存")
        self.assertEqual(page_hint(1, 3), '第 1/3 页 · 回"下一页"翻页')
        self.assertEqual(page_hint(2, 3), '第 2/3 页 · 回"上一页"或"下一页"')
        self.assertEqual(page_hint(3, 3), '第 3/3 页 · 回"上一页"往前翻')
        self.assertEqual(note_for(1, 3), '回复序号保存\n第 1/3 页 · 回"下一页"翻页')


if __name__ == "__main__":
    unittest.main()
