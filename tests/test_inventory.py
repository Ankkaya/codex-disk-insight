"""Windows regressions. Only synthetic fixtures under a temporary profile."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/codex-disk-insight/scripts'
sys.path.insert(0, str(SCRIPTS))


class ShellTests(unittest.TestCase):
    def test_unconfirmed_recycle_fails_without_deleting(self):
        import win_recycle
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'保留.txt'
            path.write_bytes(b'keep')
            # Exercise COM setup and cleanup but never perform a real transfer.
            with patch.object(win_recycle,'_recycle',return_value=0) as transfer:
                with self.assertRaisesRegex(OSError,'未确认'):
                    win_recycle.recycle(path)
                transfer.assert_called_once()
            self.assertEqual(path.read_bytes(),b'keep')


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / '模拟用户'
        self.codex = self.home / '.codex'
        self.a = self.home / 'Documents/A'
        self.b = self.home / 'Documents/B'
        for directory in (self.codex / 'sessions', self.a, self.b):
            directory.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, USERPROFILE=str(self.home),
                                     CODEX_HOME=str(self.codex),
                                     LOCALAPPDATA=str(self.home / 'AppData/Local')))
        # Modules resolve per-profile constants on import.
        for name in ('project_catalog', 'project_inventory', 'project_scan'):
            sys.modules.pop(name, None)
        import project_inventory as app
        self.assertEqual(app.HOME, self.home)
        self.assertEqual(app.CODEX, self.codex)
        self.assertTrue(app.DATA.is_relative_to(self.home))
        self.app = app
        self.file = self.a / 'sample.mp4'
        self.file.write_bytes(b'abc')
        self.log = self.codex / 'sessions/session.jsonl'
        self.configure(A=self.a, B=self.b)
        self.sql('state_2', 'CREATE TABLE threads (id, project_id, rollout_path, cwd, archived, title)')
        self.sql('thread_history_1', 'CREATE TABLE thread_items (thread_id, item_type, item_json)')
        self.inv = app.Inventory()
        self.addCleanup(self.shutdown)
        # Never send fixtures to the user's Recycle Bin during routine tests.
        # Keep each accepted root intact so tests can inspect it afterwards.
        self.bin = self.home / 'test-bin'
        self.bin.mkdir()
        self.recycle = self.enterContext(patch('win_recycle.recycle',side_effect=self.accept_item))

    def accept_item(self, path):
        dest = self.bin / path.parent.name
        dest.mkdir()
        path.rename(dest / path.name)

    def shutdown(self):
        self.inv.pool.shutdown()
        for watcher in self.inv.watchers.values():
            watcher.close()

    def configure(self, **roots):
        projects = {k: {'rootPaths': [str(v)]} for k, v in roots.items()}
        (self.codex / '.codex-global-state.json').write_text(json.dumps({
            'local-projects': projects, 'thread-project-assignments': {}}), encoding='utf8')

    def sql(self, db, statement, *args):
        with closing(sqlite3.connect(self.codex / (db + '.sqlite'))) as conn:
            conn.execute(statement, args)
            conn.commit()

    def message(self, text, thread='t', project='B'):
        self.sql('state_2', 'INSERT INTO threads VALUES (?,?,?,?,?,?)',
                 thread, project, str(self.log), None, 1, thread)
        self.sql('thread_history_1', 'INSERT INTO thread_items VALUES (?,?,?)',
                 thread, 'userMessage', json.dumps({'text': str(text)}))

    def scan(self, key=None, full=False):
        result = self.inv.scan(key, refresh=True, full=full)
        deadline = time.monotonic() + 10
        while result['running']:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.01)
            result = self.inv.scan()
        self.assertFalse(result['warning'])
        self.assertFalse(result['progress']['failed'])
        return result

    def test_refresh_and_dedup(self):
        (self.b / 'copy').hardlink_to(self.file)
        self.assertEqual(self.scan()['total'], 3)
        other = self.home / 'Documents/C'
        other.mkdir()
        (other / 'extra').write_bytes(bytes(55))
        self.configure(A=self.a, B=self.b, C=other, missing=self.home / 'Documents/Missing')
        self.assertEqual(self.scan('A')['total'], 58)
        self.assertEqual(self.inv.summary['missing']['skipped'], 1)

    def test_unrelated_chat_does_not_invalidate_project(self):
        self.message('old')
        self.scan()
        plan = self.inv.batch('preview', {'ids': ['A']})
        self.sql('thread_history_1', 'INSERT INTO thread_items VALUES (?,?,?)',
                 't', 'agentMessage', json.dumps({'text': str(self.file)}))
        self.configure(A=self.a, B=self.b, C=self.home/'Documents/C')
        self.inv.results['B']=({}, {'error':'failed'})
        self.assertTrue(self.inv.batch('remove', {'token':plan['token'],'confirmed':True})['ok'])
        self.assertFalse(self.file.exists())

    def test_reconfirm_file_and_folder(self):
        self.scan()
        self.file.write_bytes(b'longer')
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        self.assertTrue(plan['moves'][0]['resized'])
        self.file.write_bytes(b'changed')
        retry=self.inv.batch('remove',{'token':plan['token'],'confirmed':True})
        self.assertEqual(retry['changes'][0]['size'],7)
        self.assertTrue(self.file.exists())
        self.assertTrue(self.inv.batch('remove',{'token':retry['token'],'confirmed':True})['ok'])
        self.scan()
        plan=self.inv.batch('preview',{'ids':['A']})
        (self.a/'added').touch()
        os.utime(self.a,(1000000000,1000000000))
        retry=self.inv.batch('remove',{'token':plan['token'],'confirmed':True})
        self.assertTrue(retry['reconfirm'])
        self.assertTrue(self.a.exists())

    def test_overlap_and_shared_choices(self):
        nested=self.a/'nested'
        nested.mkdir()
        self.configure(A=self.a, B=self.b, C=nested)
        self.message(self.file)
        self.scan()
        self.assertIn(str(nested),self.inv.batch('preview',{'ids':['A']})['overlaps'][0])
        plan=self.inv.batch('preview',{'ids':['B']})
        self.assertIn('A',plan['moves'][1]['optional'])
        self.inv.batch('remove',{'token':plan['token'],'confirmed':True})
        self.assertTrue(self.file.exists())
        self.assertFalse(self.b.exists())

    def test_include_shared_and_restore(self):
        self.message(self.file)
        self.scan()
        plan=self.inv.batch('preview',{'ids':['B']})
        self.inv.batch('remove',{'token':plan['token'],'confirmed':True,'selected':[1]})
        self.assertFalse(self.file.exists())
        self.scan()
        self.inv.batch('restore',{'token':plan['token'],'confirmed':True})
        self.assertTrue(self.file.exists())

    def test_new_sharing_requires_opt_in(self):
        extra=self.home/'Documents/extra.mp4'
        extra.write_bytes(b'data')
        self.message(extra,'one','A')
        self.message(self.file,'internal','A')
        self.scan()
        plan=self.inv.batch('preview',{'ids':['A']})
        self.assertNotIn('optional',plan['moves'][1])
        self.message(extra,'two','B')
        retry=self.inv.batch('remove',{'token':plan['token'],'confirmed':True})
        self.assertEqual(retry['optional'][0]['src'],str(extra))
        self.assertTrue(self.file.exists())
        self.inv.batch('remove',{'token':retry['token'],'confirmed':True})
        self.assertTrue(extra.exists())
        self.assertFalse(self.file.exists())

    def test_replacement_still_blocked(self):
        self.scan()
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        self.file.rename(self.a/'original')
        self.file.write_bytes(b'abc')
        with self.assertRaisesRegex(self.app.RecoveryError,'身份'):
            self.inv.batch('remove',{'token':plan['token'],'confirmed':True})
        self.assertTrue(self.file.exists())

    def test_partial_history(self):
        self.message('old')
        self.log.write_text(json.dumps({'type': 'response_item', 'payload': {
            'type': 'message', 'role': 'assistant', 'content': [{'text': str(self.file)}]}}),
            encoding='utf8')
        self.assertEqual(self.scan(full=True)['total'], 3)
        self.assertEqual(self.inv.chat_details('B', 't', 0)['count'], 1)
        self.assertEqual(self.inv.treemap('B', (), 0)['total'], 3)

    def test_fallback_and_read_only(self):
        self.message(self.file)
        self.sql('thread_history_2', 'CREATE TABLE unknown (id)')
        self.scan()
        self.assertEqual(self.inv.chat_details('B', 't', 0)['count'], 1)
        (self.codex / 'state_2.sqlite').rename(self.codex / 'disabled')
        result = self.inv.scan(refresh=True)
        self.assertIn('只读模式', result['warning'])
        while self.inv.running:
            time.sleep(.01)
        with self.assertRaises(self.app.RecoveryError):
            self.inv.batch('preview', {'ids': ['A']})

    def test_shared_source_without_external_accounting(self):
        source = self.a / 'code.py'
        source.write_text('pass')
        self.message(source)
        self.scan()
        self.assertEqual(self.inv.summary['B']['size'], 0)
        plan = self.inv.batch('preview', {'ids': ['A']})
        self.assertEqual([m['src'] for m in plan['moves']], [str(self.a)])

    def test_directory_mentions_allow_project_preview(self):
        folder = self.a / 'bin'
        folder.mkdir()
        self.message(self.a, 'root', 'B')
        self.message(folder, 'nested', 'B')
        self.scan()
        plan = self.inv.batch('preview', {'ids': ['A']})
        self.assertEqual([m['src'] for m in plan['moves']], [str(self.a)])
        self.assertTrue(folder.exists())

    def test_shared_chat_warning(self):
        self.message(self.file, 'one', 'A')
        self.message(self.file, 'two', 'A')
        self.scan()
        plan = self.inv.batch('preview-files', {'id': 'A', 'chat': 'one', 'paths': [str(self.file)]})
        self.assertIn('其他聊天', plan['moves'][0]['warning'])

    def test_recovery_restart_and_no_overwrite(self):
        self.scan()
        vault = self.inv.recovery
        plan = self.inv.batch('preview-files', {'id': 'A', 'paths': [str(self.file)]})
        vault.apply(self.inv, plan['token'], False)
        self.assertFalse(self.file.exists())
        manifest = vault.base / (plan['token'] + '.json')
        legacy = json.loads(manifest.read_text('utf8'))
        del legacy['schema']
        manifest.write_text(json.dumps(legacy), encoding='utf8')
        (vault.base / 'broken.json').write_text('{')
        (vault.base / 'bad.json').write_text('{}')
        loaded = self.app.Inventory().recovery
        self.assertEqual(loaded.invalid, 2)
        self.assertEqual(len(loaded.summary()), 1)
        self.file.write_bytes(b'other')
        with self.assertRaisesRegex(self.app.RecoveryError, '未覆盖'):
            loaded.apply(self.inv, plan['token'], True)
        self.assertEqual(self.file.read_bytes(), b'other')
        self.file.rename(self.a / 'other')
        loaded.apply(self.inv, plan['token'], True)
        self.assertEqual(self.file.read_bytes(), b'abc')

    def test_delete_one_and_restore_remainder(self):
        other=self.a/'keep.mp4'
        other.write_bytes(b'keep')
        self.scan()
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file),str(other)]})
        token=plan['token']
        self.inv.recovery.apply(self.inv,token,False)
        self.file.write_bytes(b'new original')
        index=next(i for i,m in enumerate(plan['moves']) if m['src']==str(self.file))
        preview=self.inv.batch('preview-delete',{'token':token,'indices':[index]})
        self.assertTrue(preview['recycleBin'])
        ticket=preview['ticket']
        with self.assertRaises(self.app.RecoveryError):
            self.inv.batch('delete-files',{'ticket':ticket})
        self.recycle.assert_not_called()
        result=self.inv.batch('delete-files',{'ticket':ticket,'confirmed':True})
        self.assertEqual(result,{'deleted':1,'failed':[]})
        staged=Path(preview['files'][0]['binPath'])
        self.recycle.assert_called_once_with(staged)
        self.assertFalse(staged.parent.exists())
        self.assertEqual((self.bin/staged.parent.name/self.file.name).read_bytes(),b'abc')
        with self.assertRaises(self.app.RecoveryError):
            self.inv.batch('delete-files',{'ticket':ticket,'confirmed':True})
        vault=self.app.Inventory().recovery
        self.assertEqual(vault.summary()[0]['total'],4)
        vault.apply(self.inv,token,True)
        self.assertEqual(other.read_bytes(),b'keep')
        self.assertEqual(self.file.read_bytes(),b'new original')

    def test_delete_failure_and_retry_last_file(self):
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        token=plan['token']
        vault.apply(self.inv,token,False)
        ticket=vault.preview_delete(token,[0])['ticket']
        self.recycle.side_effect=PermissionError('busy')
        result=vault.delete_files(ticket)
        self.assertEqual(result['deleted'],0)
        self.assertEqual(len(result['failed']),1)
        self.assertEqual(Path(plan['moves'][0]['dst']).read_bytes(),b'abc')
        self.recycle.side_effect=self.accept_item
        ticket=vault.preview_delete(token,[0])['ticket']
        self.assertEqual(vault.delete_files(ticket)['deleted'],1)
        self.assertFalse(self.app.Inventory().recovery.summary())

    def test_recycle_partial_failure_and_duplicate_names(self):
        nested=self.a/'子目录'
        nested.mkdir()
        duplicate=nested/self.file.name
        duplicate.write_bytes(b'keep')
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file),str(duplicate)]})
        token=plan['token']
        vault.apply(self.inv,token,False)
        preview=vault.preview_delete(token,[0,1])
        paths=[Path(f['binPath']) for f in preview['files']]
        self.assertNotEqual(paths[0].parent,paths[1].parent)
        self.assertEqual([p.name for p in paths],[self.file.name]*2)
        def accept_one(path):
            if path.read_bytes()==b'abc':
                self.accept_item(path)
            # Simulate a cancelled Shell call that leaves the other item in place.
        self.recycle.side_effect=accept_one
        result=vault.delete_files(preview['ticket'])
        self.assertEqual(result['deleted'],1)
        self.assertEqual([f['path'] for f in result['failed']],[str(duplicate)])
        loaded=self.app.Inventory().recovery
        self.assertEqual(loaded.summary()[0]['total'],4)
        loaded.apply(self.inv,token,True)
        self.assertEqual(duplicate.read_bytes(),b'keep')
        self.assertFalse(self.file.exists())

    def test_recycle_restart_during_staging(self):
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        token=plan['token']
        vault.apply(self.inv,token,False)
        move=plan['moves'][0]
        staged=vault.bin_path(move)
        vault.save(token,dict(vault.records[token],deleting=[0]))
        staged.parent.mkdir()
        Path(move['dst']).rename(staged)
        loaded=self.app.Inventory().recovery
        self.assertEqual(loaded.invalid,0)
        self.assertFalse(staged.parent.exists())
        loaded.apply(self.inv,token,True)
        self.assertEqual(self.file.read_bytes(),b'abc')
        self.recycle.assert_not_called()

    def test_recycle_staging_collision_does_not_overwrite(self):
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        token=plan['token']
        vault.apply(self.inv,token,False)
        preview=vault.preview_delete(token,[0])
        staged=Path(preview['files'][0]['binPath'])
        staged.parent.mkdir()
        staged.write_bytes(b'other')
        result=vault.delete_files(preview['ticket'])
        self.assertEqual(result['deleted'],0)
        self.assertEqual(len(result['failed']),1)
        self.recycle.assert_not_called()
        self.assertEqual(staged.read_bytes(),b'other')
        self.assertEqual(Path(plan['moves'][0]['dst']).read_bytes(),b'abc')

    def test_recycle_folder_failure_preserves_tree_and_record(self):
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview',{'ids':['A']})
        token=plan['token']
        vault.apply(self.inv,token,False)
        before=vault.summary()
        ticket=vault.preview_delete(token,None,whole=True)['ticket']
        self.recycle.side_effect=OSError('recycling unavailable')
        result=vault.delete_files(ticket)
        self.assertEqual(result['deleted'],0)
        self.assertEqual(result['failed'][0]['path'],str(self.a))
        self.assertEqual(vault.summary(),before)
        loaded=self.app.Inventory().recovery
        loaded.apply(self.inv,token,True)
        self.assertEqual(self.file.read_bytes(),b'abc')

    def test_delete_rejects_folder_and_substitution(self):
        self.scan()
        vault=self.inv.recovery
        plan=self.inv.batch('preview',{'ids':['A']})
        vault.apply(self.inv,plan['token'],False)
        with self.assertRaises(self.app.RecoveryError):
            vault.preview_delete(plan['token'],[0])
        vault.apply(self.inv,plan['token'],True)
        plan=self.inv.batch('preview-files',{'id':'A','paths':[str(self.file)]})
        vault.apply(self.inv,plan['token'],False)
        ticket=vault.preview_delete(plan['token'],[0])['ticket']
        dst=Path(plan['moves'][0]['dst'])
        dst.rename(dst.with_suffix('.old'))
        dst.write_bytes(b'abc')
        with self.assertRaises(self.app.RecoveryError):
            vault.delete_files(ticket)
        self.assertTrue(dst.exists())

    def test_delete_complete_record(self):
        nested=self.a/'nested'
        nested.mkdir()
        (nested/'child').write_bytes(b'1234')
        extra=self.home/'Documents/outside.mp4'
        extra.write_bytes(b'test')
        self.message(extra,'one','A')
        self.scan()
        plan=self.inv.batch('preview',{'ids':['A']})
        token=plan['token']
        vault=self.inv.recovery
        vault.apply(self.inv,token,False)
        self.a.mkdir()
        self.file.write_bytes(b'keep')
        request={'token':token}
        preview=self.inv.batch('preview-delete-record',request)
        self.assertEqual(preview['files'][0]['count'],2)
        root=Path(plan['moves'][0]['dst'])
        (root/'added').touch()
        with self.assertRaisesRegex(self.app.RecoveryError,'目录内容'):
            vault.delete_files(preview['ticket'])
        self.recycle.assert_not_called()
        self.assertTrue(root.exists())
        preview=self.inv.batch('preview-delete-record',request)
        result=self.inv.batch('delete-files',{'ticket':preview['ticket'],'confirmed':True})
        self.assertEqual(result,{'deleted':2,'failed':[]})
        self.assertTrue(preview['recycleBin'])
        self.assertEqual(self.recycle.call_count,2)
        folder=Path(preview['files'][0]['binPath'])
        self.assertEqual((self.bin/folder.parent.name/self.a.name/'nested/child').read_bytes(),b'1234')
        self.assertFalse(root.exists())
        self.assertFalse(self.app.Inventory().recovery.summary())
        self.assertEqual(self.file.read_bytes(),b'keep')

    def test_cancel_running_bulk_and_retry(self):
        for i in range(80):
            (self.a/str(i)).touch()
        self.scan()
        request=dict(id='A',category='',count=81,previewId='running')
        entered,release=threading.Event(),threading.Event()
        original=self.inv.recovery.stat
        calls=[]
        def slow_stat(path):
            calls.append(path)
            if len(calls)==3:
                entered.set()
                release.wait(3)
            return original(path)
        with patch.object(self.inv.recovery,'stat',slow_stat), ThreadPoolExecutor(2) as pool:
            future=pool.submit(self.inv.batch,'preview-all-files',request)
            try:
                self.assertTrue(entered.wait(3))
                cancel=pool.submit(self.inv.batch,'cancel-preview',{'previewId':'running'})
                self.assertTrue(cancel.result(timeout=1)['cancelled'])
            finally:
                release.set()
            with self.assertRaisesRegex(self.app.RecoveryError,'取消检查'):
                future.result(timeout=2)
        self.assertEqual(len(calls),3)
        self.assertFalse(self.inv.recovery.plans)
        self.assertFalse(self.inv.preview_jobs)
        self.assertTrue(self.file.exists())
        retry=self.inv.batch('preview-all-files',dict(request,previewId='next'))
        self.assertEqual(retry['count'],81)
        self.inv.batch('cancel-preview',{'previewId':'running'})
        self.assertIn(retry['token'],self.inv.recovery.plans)
        self.inv.batch('cancel-preview',{'previewId':'next'})
        self.assertFalse(self.inv.recovery.plans)

    def test_cancel_before_request_and_after_plan(self):
        self.scan()
        request=dict(ids=['A'],previewId='early')
        self.inv.batch('cancel-preview',request)
        with self.assertRaisesRegex(self.app.RecoveryError,'取消检查'):
            self.inv.batch('preview',request)
        def cancel(*args):
            self.inv.batch('cancel-preview',{'previewId':'late'})
            return set()
        with patch.object(self.inv,'risks',side_effect=cancel):
            with self.assertRaisesRegex(self.app.RecoveryError,'取消检查'):
                self.inv.batch('preview',dict(request,previewId='late'))
        self.assertFalse(self.inv.recovery.plans)
        self.assertFalse(self.inv.preview_jobs)
        self.assertTrue(self.file.exists())

    def test_pagination(self):
        for i in range(101):
            (self.a / str(i)).write_bytes(bytes(i))
        self.scan()
        page = self.inv.details('A', 50, '其他')
        self.assertEqual(page['count'], 101)
        self.assertEqual([f['size'] for f in page['files']], list(range(50, 0, -1)))


if __name__ == '__main__':
    unittest.main()
