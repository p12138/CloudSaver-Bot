import unittest
from unittest.mock import Mock

from csw.quark_drive import DriveError, QuarkDrive, ShareResult


def response(data, status=200):
    item = Mock()
    item.json.return_value = data
    item.status_code = status
    item.raise_for_status.return_value = None
    return item


class QuarkDriveTests(unittest.TestCase):
    def setUp(self):
        self.drive = QuarkDrive("cookie=x")
        self.drive.session.request = Mock()

    def test_list_dir_paginates_using_total_when_has_more_is_null(self):
        rows_1 = [{"fid": str(i), "file_name": f"f{i}", "dir": 0, "size": 1} for i in range(50)]
        rows_2 = [{"fid": "50", "file_name": "last", "dir": 1, "size": 0}]
        self.drive.session.request.side_effect = [
            response({"status": 200, "code": 0, "data": {"list": rows_1, "metadata": {"_total": 51, "_has_more": None}}}),
            response({"status": 200, "code": 0, "data": {"list": rows_2, "metadata": {"_total": 51, "_has_more": None}}}),
        ]
        items = self.drive.list_dir("abc")
        self.assertEqual(len(items), 51)
        self.assertTrue(items[-1].is_dir)
        self.assertEqual(self.drive.session.request.call_args_list[1].kwargs["params"]["_page"], 2)

    def test_move_body_excludes_current_directory_fid(self):
        self.drive.session.request.return_value = response({"status": 200, "code": 0, "data": {"task_id": "t1"}})
        self.assertEqual(self.drive.move(["f1"], "d2"), "t1")
        body = self.drive.session.request.call_args.kwargs["json"]
        self.assertNotIn("current_dir_fid", body)
        self.assertEqual(body["filelist"], ["f1"])

    def test_delete_posts_task_payload(self):
        self.drive.session.request.return_value = response({"status": 200, "code": 0, "data": {"task_id": "d1"}})
        self.assertEqual(self.drive.delete(["f1", "f2"]), "d1")
        call = self.drive.session.request.call_args
        self.assertEqual(call.args, ("POST", "https://drive-pc.quark.cn/1/clouddrive/file/delete"))
        self.assertEqual(call.kwargs["json"], {
            "action_type": 1, "filelist": ["f1", "f2"], "exclude_fids": [],
        })

        self.drive.session.request.reset_mock()
        self.drive.wait_task = Mock(return_value=True)
        self.drive.session.request.return_value = response({"status": 200, "code": 0, "data": {"task_id": "d2"}})
        self.assertIsNone(self.drive.delete_sync(["f3"], timeout=5))
        self.drive.wait_task.assert_called_once_with("d2", 5)

    def test_share_full_flow(self):
        self.drive.session.request.side_effect = [
            response({"status": 200, "code": 0, "data": {"task_id": "s1"}}),
            response({"status": 200, "code": 0, "data": {"status": 2, "share_id": "sid1"}}),
            response({"status": 200, "code": 0, "data": {"list": [{
                "share_url": "https://pan.quark.cn/s/3e51193bfb0e",
                "pwd_id": "3e51193bfb0e", "share_id": "sid1",
                "title": "电影合集", "status": 1, "expired_at": 0,
            }]}}),
        ]
        result = self.drive.share(["f1", "f2"], "电影合集")
        self.assertIsInstance(result, ShareResult)
        self.assertEqual(result.share_id, "sid1")
        self.assertEqual(result.url, "https://pan.quark.cn/s/3e51193bfb0e")
        self.assertEqual(result.passcode, "")
        self.assertEqual(result.title, "电影合集")
        share_call, detail_call = self.drive.session.request.call_args_list[0], self.drive.session.request.call_args_list[2]
        self.assertEqual(share_call.kwargs["json"], {
            "fid_list": ["f1", "f2"], "title": "电影合集",
            "url_type": 1, "expired_type": 1, "passcode": "",
        })
        self.assertEqual(detail_call.kwargs["params"]["share_id"], "sid1")

    def test_share_raises_when_audit_not_passed(self):
        self.drive.session.request.side_effect = [
            response({"status": 200, "code": 0, "data": {"task_id": "s2"}}),
            response({"status": 200, "code": 0, "data": {"status": 2, "share_id": "sid2"}}),
            response({"status": 200, "code": 0, "data": {"list": [{"status": 0, "share_url": "x"}]}}),
        ]
        with self.assertRaisesRegex(DriveError, "审核"):
            self.drive.share(["f1"], "待审核")

    def test_delete_empty_list_raises(self):
        with self.assertRaisesRegex(DriveError, "没有要删除的文件"):
            self.drive.delete([])
        self.drive.session.request.assert_not_called()

    def test_nonzero_code_raises_drive_error(self):
        self.drive.session.request.return_value = response({"status": 400, "code": 14001, "message": "Bad Parameter"}, 400)
        with self.assertRaises(DriveError) as caught:
            self.drive.rename("f1", "new")
        self.assertEqual(caught.exception.code, 14001)

    def test_non_json_response_explains_login_may_be_expired(self):
        bad = Mock()
        bad.status_code = 200
        bad.json.side_effect = ValueError("not json")
        self.drive.session.request.return_value = bad
        with self.assertRaisesRegex(DriveError, "登录可能已失效"):
            self.drive.list_dir()


if __name__ == "__main__":
    unittest.main()
