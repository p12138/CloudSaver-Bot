# -*- coding: utf-8 -*-
"""把在线字幕文本上传到夸克视频同目录，复用 F14 同名自动挂载。"""
from __future__ import annotations

import base64
import hashlib
import json
import posixpath
import time
from datetime import datetime, timezone

BASE = 'https://drive-pc.quark.cn/1/clouddrive'
PARAMS = {'pr': 'ucpro', 'fr': 'pc', 'uc_param_str': ''}
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 '
      'Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch')
OSS_UA_PUT = 'aliyun-sdk-js/1.0.0 Chrome Mobile 139.0.0.0 on Google Nexus 5 (Android 6.0)'
OSS_UA_POST = 'aliyun-sdk-js/1.0.0 Chrome 139.0.0.0 on OS X 10.15.7 64-bit'
MIME = 'application/x-subrip'
MAX_UPLOAD_BYTES = 2 * 1024 * 1024


class QuarkUploadError(RuntimeError):
    pass


def upload_subtitle_bytes(drive, parent_fid: str, remote_name: str, raw: bytes) -> dict:
    """单分片 OSS 上传流程（pre → hash → PUT auth → PUT → POST complete → finish）。"""
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise QuarkUploadError('字幕大小超出 0–2MB 限制')
    s = drive.session
    cookie0 = s.headers.get('Cookie', '')

    def api(method, path, **kw):
        resp = s.request(method, BASE + path, params=PARAMS, timeout=60, **kw)
        puus = resp.cookies.get('__puus')
        if puus and '__puus=' not in s.headers.get('Cookie', ''):
            s.headers['Cookie'] = (cookie0 + '; __puus=' + str(puus)).strip('; ')
        if resp.status_code >= 400:
            raise QuarkUploadError('上传接口 HTTP %s' % resp.status_code)
        data = resp.json()
        if int(data.get('code') or 0) != 0 or data.get('status') != 200:
            raise QuarkUploadError(str(data.get('message') or '上传接口错误'))
        return data.get('data') or {}

    now = int(time.time() * 1000)
    pre = api('POST', '/file/upload/pre', json={
        'ccp_hash_update': True, 'parallel_upload': False,
        'pdir_fid': str(parent_fid), 'dir_name': '', 'size': len(raw),
        'file_name': remote_name, 'format_type': 0,
        'l_updated_at': now, 'l_created_at': now,
    })
    task_id = pre['task_id']
    auth_info = pre['auth_info']
    upload_id = pre['upload_id']
    obj_key = pre['obj_key']
    bucket = pre.get('bucket') or 'ul-zb'
    callback = pre.get('callback') or {}

    api('POST', '/file/update/hash', json={
        'task_id': task_id,
        'md5': hashlib.md5(raw).hexdigest(),
        'sha1': hashlib.sha1(raw).hexdigest(),
    })

    oss_date = datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')
    put_meta = ('PUT\n\n' + MIME + '\n' + oss_date + '\n'
                f'x-oss-date:{oss_date}\nx-oss-user-agent:{OSS_UA_PUT}\n'
                f'/{bucket}/{obj_key}?partNumber=1&uploadId={upload_id}')
    put_auth = api('POST', '/file/upload/auth', json={
        'task_id': task_id, 'auth_info': auth_info, 'auth_meta': put_meta,
    }).get('auth_key') or ''
    r = s.put(f'https://{bucket}.pds.quark.cn/{obj_key}?partNumber=1&uploadId={upload_id}',
              data=raw, timeout=120, headers={
                  'Content-Type': MIME, 'x-oss-date': oss_date,
                  'x-oss-user-agent': OSS_UA_PUT, 'authorization': put_auth,
              })
    if r.status_code != 200:
        raise QuarkUploadError('OSS 分片上传失败 HTTP %s' % r.status_code)
    etag = (r.headers.get('etag') or '').strip('"')
    if not etag:
        raise QuarkUploadError('OSS 未返回 ETag')

    xml_data = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<CompleteMultipartUpload>\n<Part>\n<PartNumber>1</PartNumber>\n'
                f'<ETag>"{etag}"</ETag>\n</Part>\n</CompleteMultipartUpload>')
    xml_md5 = base64.b64encode(hashlib.md5(xml_data.encode('utf-8')).digest()).decode('utf-8')
    cb_b64 = base64.b64encode(json.dumps(callback, separators=(',', ':')).encode('utf-8')).decode('utf-8')
    oss_date2 = datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')
    post_meta = ('POST\n' + xml_md5 + '\napplication/xml\n' + oss_date2 + '\n'
                 f'x-oss-callback:{cb_b64}\nx-oss-date:{oss_date2}\n'
                 f'x-oss-user-agent:{OSS_UA_POST}\n'
                 f'/{bucket}/{obj_key}?uploadId={upload_id}')
    post_auth = api('POST', '/file/upload/auth', json={
        'task_id': task_id, 'auth_info': auth_info, 'auth_meta': post_meta,
    }).get('auth_key') or ''
    r2 = s.post(f'https://{bucket}.pds.quark.cn/{obj_key}?uploadId={upload_id}',
                data=xml_data.encode('utf-8'), timeout=120, headers={
                    'Content-Type': 'application/xml', 'x-oss-date': oss_date2,
                    'x-oss-user-agent': OSS_UA_POST, 'authorization': post_auth,
                    'x-oss-callback': cb_b64, 'Content-MD5': xml_md5,
                })
    if r2.status_code not in (200, 203):
        raise QuarkUploadError('OSS 合并失败 HTTP %s' % r2.status_code)
    api('POST', '/file/upload/finish', json={'task_id': task_id, 'obj_key': obj_key})
    return {'name': remote_name, 'size': len(raw), 'fid': pre.get('fid') or ''}


def upload_subtitle_for_video(service, video_path: str, filename: str, raw: bytes) -> dict:
    """解析视频父目录 fid → 上传同名兄弟字幕 → 清 WebDAV 缓存。"""
    base = posixpath.dirname(posixpath.normpath('/' + str(video_path or '').lstrip('/')))
    drive = service._make_drive()
    parent = service._stat_cached(drive, base)
    fid = getattr(parent, 'fid', '0') or '0'
    result = upload_subtitle_bytes(drive, fid, posixpath.basename(filename), raw)
    service.invalidate_paths(video_path)
    return result
