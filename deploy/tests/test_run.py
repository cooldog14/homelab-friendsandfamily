import os
import unittest
from unittest.mock import patch

from deploy import run


class RunTests(unittest.TestCase):
    def test_dirty_tree_blocks_deployment(self):
        def git(*args):
            if args[:2] == ('rev-parse', 'HEAD'):
                return 'a' * 40
            if args[:2] == ('status', '--porcelain'):
                return ' M host/backup.sh'
            return ''

        with patch.object(run, 'git', side_effect=git):
            with self.assertRaises(SystemExit) as error:
                run.main('plan', 'apps')
        self.assertIn('dirty', str(error.exception))

    def test_apps_apply_requires_reviewed_fingerprint_and_published_main(self):
        sha = 'a' * 40
        other = 'b' * 40
        fingerprint = 'c' * 24
        origin = [sha + '\trefs/heads/main']
        env = {'HOST': 'chill-01', 'VPS_SSH': 'ssh vps'}

        def git(*args):
            if args[:2] == ('rev-parse', 'HEAD'):
                return sha
            if args[:2] == ('status', '--porcelain'):
                return ''
            if args[0:1] == ('ls-remote',):
                return origin[0]
            return ''

        with patch.dict(os.environ, env, clear=True), \
                patch.object(run, 'git', side_effect=git), \
                patch.object(run.sp, 'check_output', return_value=b''), \
                patch.object(run.sp, 'run') as execute:
            for approval in ('', sha, f'{sha}:bad'):
                with self.subTest(approval=approval), \
                        patch.dict(os.environ, {'APPROVE': approval}):
                    with self.assertRaises(SystemExit):
                        run.main('apply', 'apps')
            execute.assert_not_called()
            origin[0] = other + '\trefs/heads/main'
            with patch.dict(os.environ, {'APPROVE': f'{sha}:{fingerprint}'}):
                with self.assertRaises(SystemExit):
                    run.main('apply', 'apps')
            execute.assert_not_called()
            origin[0] = sha + '\trefs/heads/main'
            with patch.dict(os.environ, {'APPROVE': f'{sha}:{fingerprint}'}):
                run.main('apply', 'apps')
            execute.assert_called_once()
            remote = execute.call_args.args[0][-1]
            self.assertIn(f'deploy/apps.py apply {sha} {fingerprint}', remote)

    def test_host_apply_requires_a_unit(self):
        with patch.object(run, 'git', return_value='a' * 40):
            with self.assertRaises(SystemExit) as error:
                run.main('apply', 'host')
        self.assertIn('UNIT', str(error.exception))

    def test_malice_apply_uses_malice_ssh_without_sudo(self):
        sha = 'a' * 40

        def git(*args):
            if args[:2] == ('rev-parse', 'HEAD'):
                return sha
            if args[:2] == ('status', '--porcelain'):
                return ''
            if args[0:1] == ('ls-remote',):
                return sha + '\trefs/heads/main'
            return ''

        with patch.dict(os.environ, {'APPROVE': sha, 'MALICE_SSH': 'ssh malice'}, clear=True), \
                patch.object(run, 'git', side_effect=git), \
                patch.object(run.sp, 'check_output', return_value=b''), \
                patch.object(run.sp, 'run') as execute:
            run.main('apply', 'malice')
        execute.assert_called_once()
        argv = execute.call_args.args[0]
        self.assertIn('malice', argv)
        self.assertIn('deploy/malice.sh apply', argv[-1])
        self.assertNotIn('sudo -n', argv[-1])


if __name__ == '__main__':
    unittest.main()
