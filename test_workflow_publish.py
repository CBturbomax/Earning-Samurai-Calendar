"""Exercise the actual workflow shell against competing local Git clones.

저장은 merge 가 아니라 save_owned.sh 가 한다(11/04): 제 파일만 최신 main 위에 얹어 민다.
그래서 지키는 것은 넷 — 제 파일은 올라간다 · 남의 자료와 코드는 안 덮는다 · 푸시에 지면 다시 한다 ·
끝내 못 올리면 실패로 끝나고 복구본이 남는다.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent
OWNED = {'collect.yml': 'earnings.json', 'numbers.yml': 'financials.json'}   # 워크플로마다 제 파일 하나씩


def run(cwd, *args, check=True, env=None):
    return subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=check, env=env)


def publish_script(workflow):
    text = (ROOT / '.github/workflows' / workflow).read_text(encoding='utf-8')
    block = text.split('      - name: 저장소에 반영\n', 1)[1]
    block = block.split('        run: |\n', 1)[1]
    return textwrap.dedent(block.split('\n      - ', 1)[0])


class PublishTests(unittest.TestCase):
    def fixture(self, root, own):
        remote, local, peer = (root / n for n in ('remote.git', 'local', 'peer'))
        run(root, 'git', 'init', '--bare', '--initial-branch=main', str(remote))
        run(root, 'git', 'clone', str(remote), str(local))
        self.identity(local)
        shutil.copytree(ROOT / '.github/scripts', local / '.github/scripts')
        (local / 'data').mkdir()
        (local / 'data' / own).write_text('{"collected": 1}\n')
        (local / 'data/other.json').write_text('{"other": 1}\n')
        (local / 'build.py').write_text(
            'import json\nfrom pathlib import Path\n'
            'd = {p.name: json.loads(p.read_text()) for p in Path("data").glob("*.json")}\n'
            's = json.dumps(d, sort_keys=True)\n'
            'Path("index.html").write_text(s)\n'
            'Path("version.txt").write_text(__import__("hashlib").sha256(s.encode()).hexdigest())\n')
        self.build(local)
        self.commit(local)
        run(local, 'git', 'push', 'origin', 'main')
        run(root, 'git', 'clone', str(remote), str(peer))
        self.identity(peer)
        return remote, local, peer

    def identity(self, path):
        run(path, 'git', 'config', 'user.name', 'Test')
        run(path, 'git', 'config', 'user.email', 'test@example.invalid')

    def commit(self, path):
        run(path, 'git', 'add', '.')
        run(path, 'git', 'commit', '-m', 'fixture')

    def build(self, path):
        run(path, 'python3', 'build.py')

    def hook(self, path, body):
        path.write_text('#!/bin/sh\n' + body)
        path.chmod(0o755)

    def publish(self, local, root, workflow):
        bin_ = root / 'bin'
        bin_.mkdir()
        self.hook(bin_ / 'sleep', 'exit 0\n')          # 다시 밀기 전의 쉬는 시간은 건너뛴다
        env = dict(os.environ, BR='main', RUNNER_TEMP=str(root), PATH=f"{bin_}:{os.environ['PATH']}",
                   GITHUB_RUN_ID='test', GITHUB_RUN_ATTEMPT='1')
        return run(local, 'bash', '-e', '-c', publish_script(workflow), check=False, env=env)

    def show(self, remote, path):
        return run(remote, 'git', 'show', 'main:' + path).stdout

    def each(self, scenario):
        for workflow, own in OWNED.items():
            with self.subTest(workflow=workflow), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                scenario(root, workflow, own, *self.fixture(root, own))

    def collect(self, local, own):
        (local / 'data' / own).write_text('{"collected": 2}\n')

    def test_both_collectors_data_and_page_survive(self):
        def scenario(root, workflow, own, remote, local, peer):
            self.collect(local, own)
            self.build(local)
            (peer / 'data/peer.json').write_text('{"collected": 3}\n')
            self.build(peer)
            self.commit(peer)
            run(peer, 'git', 'push', 'origin', 'main')
            peer_sha = run(peer, 'git', 'rev-parse', 'HEAD').stdout.strip()
            result = self.publish(local, root, workflow)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(json.loads(self.show(remote, 'index.html')), {
                own: {'collected': 2}, 'other.json': {'other': 1}, 'peer.json': {'collected': 3}})
            run(remote, 'git', 'merge-base', '--is-ancestor', peer_sha, 'main')
            self.assertEqual(run(local, 'git', 'status', '--porcelain').stdout, '')
        self.each(scenario)

    def test_push_race_retries_without_losing_remote_data(self):
        def scenario(root, workflow, own, remote, local, peer):
            self.collect(local, own)
            (peer / 'data/peer.json').write_text('{"collected": 3}\n')
            self.commit(peer)
            # 우리가 미는 바로 그 순간 남이 먼저 민다(한 번만)
            self.hook(local / '.git/hooks/pre-push',
                      f'rm -- "$0"\nenv -u GIT_DIR git -C "{peer}" push origin main\n')
            result = self.publish(local, root, workflow)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn('푸시에 졌다', result.stdout)
            self.assertEqual(json.loads(self.show(remote, 'data/' + own)), {'collected': 2})
            self.assertEqual(json.loads(self.show(remote, 'data/peer.json')), {'collected': 3})
        self.each(scenario)

    def test_other_owners_data_is_not_overwritten(self):
        def scenario(root, workflow, own, remote, local, peer):
            self.collect(local, own)
            (local / 'data/other.json').write_text('{"other": "낡은 것"}\n')
            (peer / 'data/other.json').write_text('{"other": 3}\n')
            self.commit(peer)
            run(peer, 'git', 'push', 'origin', 'main')
            result = self.publish(local, root, workflow)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(json.loads(self.show(remote, 'data/other.json')), {'other': 3})
            self.assertEqual(json.loads(self.show(remote, 'data/' + own)), {'collected': 2})
        self.each(scenario)

    def test_newer_code_on_main_is_not_overwritten(self):
        def scenario(root, workflow, own, remote, local, peer):
            self.collect(local, own)
            (local / 'build.py').write_text('raise RuntimeError("local")\n')
            run(local, 'git', 'add', 'build.py')
            run(local, 'git', 'commit', '-m', 'local code edit')
            code = (peer / 'build.py').read_text() + '# 새 코드\n'
            (peer / 'build.py').write_text(code)
            self.commit(peer)
            run(peer, 'git', 'push', 'origin', 'main')
            result = self.publish(local, root, workflow)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(self.show(remote, 'build.py'), code)
            self.assertEqual(json.loads(self.show(remote, 'index.html'))[own], {'collected': 2})
        self.each(scenario)

    def test_refused_push_fails_and_retains_recovery_copy(self):
        def scenario(root, workflow, own, remote, local, peer):
            before = run(remote, 'git', 'rev-parse', 'main').stdout
            self.collect(local, own)
            self.hook(remote / 'hooks/pre-receive', 'exit 1\n')
            result = self.publish(local, root, workflow)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertEqual(run(remote, 'git', 'rev-parse', 'main').stdout, before)
            with tarfile.open(root / 'collected-data.tar.gz') as backup:
                self.assertEqual(json.load(backup.extractfile('./data/' + own)), {'collected': 2})
        self.each(scenario)

    def test_unchanged_does_not_commit(self):
        def scenario(root, workflow, own, remote, local, peer):
            before = run(remote, 'git', 'rev-parse', 'main').stdout
            result = self.publish(local, root, workflow)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(run(remote, 'git', 'rev-parse', 'main').stdout, before)
        self.each(scenario)


if __name__ == '__main__':
    unittest.main()
