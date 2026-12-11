#!/usr/bin/env python3
"""Cases for bash-policy-gate.py: python3 hooks/test_bash_policy_gate.py"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("gate", os.path.join(HERE, "bash-policy-gate.py"))
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def kind(command, cwd=None):
    result = gate.verdict(command, cwd)
    return result[0] if result else None


class Commit(unittest.TestCase):
    def test_explicit_paths_pass(self):
        self.assertIsNone(kind('git commit src/A.kt src/B.kt -m "TASK-1 Fix" -m "Body"'))
        self.assertIsNone(kind('git commit -m "TASK-1 Fix" -- src/A.kt'))
        self.assertIsNone(kind('git -C /repo commit --amend --no-edit src/A.kt'))
        self.assertIsNone(kind('git commit -m "TASK-1 Fix" -- src/A.kt 2>&1 | tail -1'))

    def test_amend_message_only_passes(self):
        self.assertIsNone(kind('git commit --amend --only -m "TASK-1 Better subject"'))
        self.assertEqual(kind('git commit --amend -m "x"'), "deny")

    def test_empty_commit_without_the_index_passes(self):
        self.assertIsNone(kind('git commit --allow-empty --only -m "init"'))
        self.assertEqual(kind('git commit --allow-empty -m "init"'), "deny")   # takes what is staged

    def test_message_value_is_not_a_path(self):
        self.assertEqual(kind('git commit -m "src/A.kt looks like a path"'), "deny")
        self.assertEqual(kind('git commit --author "A <a@b>" -m x'), "deny")
        self.assertEqual(kind("git commit -sm 'x'"), "deny")
        self.assertEqual(kind("git commit -nm 'x'"), "deny")

    def test_bare_or_sweeping_commit_denied(self):
        self.assertEqual(kind('git commit -m "x"'), "deny")
        self.assertEqual(kind('git commit -am "x"'), "deny")
        self.assertEqual(kind('git commit --all -m x'), "deny")
        self.assertEqual(kind('git commit -m x .'), "deny")
        self.assertEqual(kind("git commit -m x -- '*.kt'"), "deny")
        self.assertEqual(kind('git commit --amend --no-edit'), "deny")
        self.assertEqual(kind('git add -A && git commit -m x'), "deny")
        self.assertEqual(kind('git commit -m x 2>&1'), "deny")      # a redirect is not a path

    def test_denial_names_the_form_to_use(self):
        for command in ('git commit -m x', 'git commit -am x', 'git commit -m x --pathspec-from-file /tmp/p'):
            reason = gate.verdict(command)[1]
            self.assertIn("-- <file", reason, command)
            self.assertIn("with !", reason, command)

    def test_directory_path_is_a_sweep(self):
        with tempfile.TemporaryDirectory() as repo:
            os.makedirs(os.path.join(repo, "src", "main"))
            open(os.path.join(repo, "src", "A.kt"), "w").close()
            self.assertEqual(kind('git commit -m x -- src', repo), "deny")
            self.assertEqual(kind('git commit -m x src/main/', repo), "deny")
            self.assertEqual(kind(f'git -C {repo} commit -m x -- src', "/"), "deny")
            self.assertIsNone(kind('git commit -m x -- src/A.kt', repo))
            self.assertIsNone(kind('git commit -m x -- src/Gone.kt', repo))   # a deleted file
            os.symlink("main", os.path.join(repo, "src", "link"))
            self.assertIsNone(kind('git commit -m x -- src/link', repo))      # a link is one file
            self.assertEqual(kind('git commit -m x -- src/link/', repo), "deny")

    def test_pathspec_file_denied(self):
        # the hook cannot see the list; one built from the index is the whole index
        self.assertEqual(kind('git commit -C abc123 --pathspec-from-file=/tmp/paths.txt'), "deny")
        self.assertEqual(kind('git commit -m x --pathspec-from-file /tmp/paths.txt'), "deny")

    def test_prefixes_are_seen_through(self):
        self.assertEqual(kind('GIT_EDITOR=true git commit -m x'), "deny")
        self.assertEqual(kind('env GIT_EDITOR=true git commit -m x'), "deny")
        self.assertEqual(kind('command git commit -m x'), "deny")

    def test_heredoc_denied(self):
        self.assertEqual(kind("git commit src/A.kt -m \"$(cat <<'EOF'\nTASK-1 Fix\nEOF\n)\""), "deny")
        self.assertEqual(kind("git commit -F - <<'EOF'\nTASK-1 Don't hang\nEOF"), "deny")

    def test_heredoc_elsewhere_and_arrows_in_messages_pass(self):
        self.assertIsNone(kind("git commit a.kt -m x && cat <<EOF > f\nhi\nEOF"))
        self.assertIsNone(kind("git commit a.kt -m 'a << b'"))

    def test_keywords_continuations_and_comments_hide_nothing(self):
        for cmd in ('for f in a b; do rm -rf "$f"; done', 'if true; then git reset --hard; fi',
                    '{ rm -rf x; }', '! rm -rf x', 'rm \\\n -rf x', '# clean\nrm -rf x', '(true); rm -rf x'):
            self.assertEqual(kind(cmd), "ask", cmd)

    def test_substitutions_and_launchers_hide_nothing(self):
        for cmd in ('echo "$(rm -rf x)"', 'echo `rm -rf x`', 'sudo git reset --hard HEAD~9',
                    'sudo -u bob git branch -D x', 'echo b | xargs git branch -D',
                    'git diff --name-only | xargs git checkout --'):
            self.assertEqual(kind(cmd), "ask", cmd)
        for cmd in ("git commit -m \"$(cat <<'EOF'\nfix\nEOF\n)\" a.py",
                    "git commit -m $(cat <<'EOF'\nfix\nEOF\n) a.py",
                    "git commit -m \"$(cat <<'EOF'\nDon't (really\nEOF\n)\" a.py"):
            self.assertEqual(kind(cmd), "deny", cmd)

    def test_heredoc_body_is_read_only_when_a_shell_runs_it(self):
        for cmd in ("cat <<EOF | bash\nrm -rf x\nEOF", "ssh host <<EOF\nrm -rf x\nEOF",
                    "cat <<EOF\n$(rm -rf x)\nEOF", "cat <<EOF\ndon't\nEOF\nrm -rf build",
                    "cat <<'EOF' > a.txt\ndon't\nEOF\nrm -rf build"):
            self.assertEqual(kind(cmd), "ask", cmd)
        for cmd in ('cat > s.sh <<EOF\nrm -rf "$D"\nEOF', "cat > n.md <<'EOF'\ndon't rm -rf x\nEOF\ngit status",
                    "cat > notes.md <<'EOF'\nrun `rm -rf x` to $(rm -rf y) never\nEOF",
                    "python3 - <<EOF\nprint('rm -rf x')\nEOF"):
            self.assertIsNone(kind(cmd), cmd)

    def test_text_that_only_names_a_command_passes(self):
        for cmd in ("gh pr create --body \"$(cat <<'EOF'\nrm -rf build is blocked now\nEOF\n)\"",
                    "echo '$(rm -rf x)'", 'echo \\$\\(rm -rf x\\)', 'git status # rm -rf x',
                    "git commit -m 'use `rm -rf`' a.py", 'sudo git status', 'git ls-files | xargs git add'):
            self.assertIsNone(kind(cmd), cmd)

    def test_other_commands_untouched(self):
        self.assertIsNone(kind('git log --grep=commit'))
        self.assertIsNone(kind('git show HEAD --stat'))
        self.assertIsNone(kind('echo "git commit -m x"'))
        self.assertIsNone(kind('git commit -m "unterminated'))


class Branch(unittest.TestCase):
    def test_forced_delete_or_overwrite_asks_in_any_order(self):
        for cmd in ('git branch -D x', 'git branch -df x', 'git branch -fd x', 'git branch -d -f x',
                    'git branch --delete --force x', 'git branch -f main origin/main', 'git branch -M new',
                    'git branch -C a b', 'git branch -D x 2>&1', 'git branch -D x >/dev/null'):
            self.assertEqual(kind(cmd), "ask", cmd)

    def test_listing_and_safe_delete_pass(self):
        for cmd in ('git branch -d merged', 'git branch --show-current', 'git branch -vv', 'git branch -a',
                    'git branch --contains HEAD', 'git branch -c a b', 'git branch -d merged 2>&1'):
            self.assertIsNone(kind(cmd), cmd)


class BranchDeleteOnRemote(unittest.TestCase):
    """-D passes only when the long-lived remote branches hold every change of every named branch."""

    @classmethod
    def setUpClass(cls):
        cls.repo = tempfile.mkdtemp(prefix="gate-branch-")
        run = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        cwd=cls.repo, check=True, capture_output=True, text=True).stdout.strip()

        def commit(*names):
            for name in names:
                with open(os.path.join(cls.repo, name), "w") as f:
                    f.write(name + "\n")
            run("add", *names)
            run("commit", "-q", "-m", " ".join(names))

        run("init", "-q", "-b", "main")
        commit("a.txt")
        run("switch", "-q", "-c", "unique")             # its commit is picked onto main below
        commit("b.txt")
        unique = run("rev-parse", "HEAD")
        run("switch", "-q", "main")
        commit("c.txt")                                # another parent, so the pick gets another sha
        run("cherry-pick", unique)                     # same content on main, another commit
        run("switch", "-q", "-c", "squashed")          # two commits, merged as one below
        commit("e.txt")
        commit("f.txt")
        run("switch", "-q", "-c", "squashed_plus")     # one more commit after the squash
        commit("g.txt")
        run("switch", "-q", "main")
        commit("e.txt", "f.txt")                       # the squash of `squashed`
        run("update-ref", "refs/remotes/origin/main", "HEAD")
        run("branch", "merged", "HEAD")                # every commit is on origin/main
        run("branch", "merged2", "HEAD~1")
        run("branch", "picked", unique)                # content upstream, its own commit is not
        run("switch", "-q", "-c", "lonely", "main~3")  # content nowhere else
        commit("d.txt")
        run("switch", "-q", "-c", "stale", "main")     # held only by a feature branch's ref
        commit("h.txt")
        run("update-ref", "refs/remotes/origin/feature-x", "HEAD")
        run("switch", "-q", "-c", "patched", "main")   # held by a long-lived patch branch
        commit("i.txt")
        run("update-ref", "refs/remotes/origin/2.4.1-patch", "HEAD")
        run("switch", "-q", "main")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.repo, ignore_errors=True)

    def test_branch_fully_on_a_remote_passes(self):
        for cmd in ('git branch -D merged', 'git branch -D merged merged2', 'git branch -df merged',
                    'git branch --delete --force merged', 'git branch -D merged 2>&1', 'git branch -D patched'):
            self.assertIsNone(kind(cmd, self.repo), cmd)
        self.assertIsNone(kind(f'git -C {self.repo} branch -D merged', "/"))

    def test_branch_squashed_or_picked_upstream_passes(self):
        for cmd in ('git branch -D squashed', 'git branch -D picked', 'git branch -D unique',
                    'git branch -D merged squashed'):
            self.assertIsNone(kind(cmd, self.repo), cmd)

    def test_a_change_off_every_long_lived_branch_asks(self):
        for cmd in ('git branch -D lonely', 'git branch -D squashed_plus', 'git branch -D stale',
                    'git branch -D merged lonely', 'git branch -D gone', 'git branch -D -r origin/main',
                    'git branch -D'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)

    def test_repo_the_hook_cannot_tell_asks(self):
        for cmd in (f'cd {self.repo} && git branch -D merged', 'GIT_DIR=/elsewhere git branch -D merged',
                    'env git branch -D merged', f'(cd {self.repo}; git branch -D merged)'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)

    def test_reset_and_rename_still_ask(self):
        for cmd in ('git branch -f merged main', 'git branch -M merged other', 'git branch -C merged other'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)


class Worktree(unittest.TestCase):
    def test_force_anywhere_asks(self):
        self.assertEqual(kind('git worktree remove ../wt --force'), "ask")
        self.assertEqual(kind('git worktree remove -f ../wt'), "ask")

    def test_plain_remove_and_list_pass(self):
        self.assertIsNone(kind('git worktree remove ../wt'))
        self.assertIsNone(kind('git worktree list --porcelain'))


class Switch(unittest.TestCase):
    def test_discarding_forms_ask(self):
        for cmd in ('git switch --discard-changes main', 'git switch -f main', 'git switch -C x',
                    'git switch --force-create x', 'git switch -C x 2>&1'):
            self.assertEqual(kind(cmd), "ask", cmd)

    def test_plain_switch_passes(self):
        self.assertIsNone(kind('git switch main'))
        self.assertIsNone(kind('git switch -c new'))
        self.assertIsNone(kind('git switch main 2>&1 | tail -1'))


def worktree_repo():
    """main: src/Foo.kt changed, src/Bar.kt and lib/Baz.kt clean, src/New.kt untracked, build.log ignored;
    `feature` adds src/Extra.kt; `2` is a branch named like a descriptor, `1.0-patch` one with a `p`."""
    repo = tempfile.mkdtemp(prefix="gate-repo-")
    run = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo,
                                    check=True, capture_output=True)

    def write(name, text):
        os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
        with open(os.path.join(repo, name), "w") as f:
            f.write(text)

    run("init", "-q", "-b", "main")
    for name in ("src/Foo.kt", "src/Bar.kt", "lib/Baz.kt"):
        write(name, name + "\n")
    write(".gitignore", "*.log\n")
    run("add", "src", "lib", ".gitignore")
    run("commit", "-q", "-m", "init")
    run("switch", "-q", "-c", "feature")
    write("src/Extra.kt", "class Extra\n")
    run("add", "src/Extra.kt")
    run("commit", "-q", "-m", "extra")
    run("switch", "-q", "main")
    run("branch", "2")                  # `git checkout 2 2>&1`
    run("branch", "1.0-patch")
    write("src/Foo.kt", "changed\n")
    write("src/New.kt", "class New\n")
    write("build.log", "log\n")
    return repo


class Checkout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = worktree_repo()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.repo, ignore_errors=True)

    def test_revisions_pass(self):
        for cmd in ('git checkout feature', 'git checkout HEAD~0', 'git checkout -b new', 'git checkout -',
                    'git checkout -b new feature', 'git checkout -b new feature 2>&1',
                    'git checkout -b new 2>&1 | tail -1', 'git checkout feature >/dev/null 2>&1',
                    'git checkout feature > out.txt', 'git checkout feature < /dev/null',
                    'git checkout -b new feature &> /dev/null', 'git checkout 2 2>&1', 'git checkout 2'):
            self.assertIsNone(kind(cmd, self.repo), cmd)
        self.assertIsNone(kind(f'git -C {self.repo} checkout feature', "/"))

    def test_repo_given_with_tilde_is_found(self):
        parent, name = os.path.split(self.repo)
        with mock.patch.dict(os.environ, {"HOME": parent}):
            self.assertIsNone(kind(f'git -C ~/{name} checkout -b new feature', "/"))
            self.assertEqual(kind(f'git -C ~/{name} checkout src/Foo.kt', "/"), "ask")
            self.assertIsNone(kind(f'git --git-dir ~/{name}/.git --work-tree ~/{name} checkout feature', "/"))
            self.assertEqual(kind(f'git -C ~/{name} checkout src/Foo.kt 2>&1', "/"), "ask")

    def test_paths_and_forcing_forms_ask(self):
        for cmd in ('git checkout src/Foo.kt', 'git checkout *.kt', 'git checkout HEAD src/Foo.kt',
                    'git checkout HEAD -- src/Foo.kt', 'git checkout -- .', 'git checkout .',
                    'git checkout -f feature', 'git checkout -B feature', 'git checkout -p',
                    'git checkout src/Foo.kt 2>&1', 'git checkout -- src/Foo.kt >/dev/null',
                    'git checkout . 2>/dev/null', 'git checkout src/Foo.kt &> /dev/null',
                    'git checkout HEAD src/Foo.kt 2>&1 | tail -1', 'git checkout --ours -- src/Foo.kt'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)

    def test_committed_paths_pass(self):
        # HEAD holds their content: `git checkout HEAD -- <paths>` undoes the command
        for cmd in ('git checkout HEAD -- src/Bar.kt', 'git checkout feature -- src/Bar.kt lib',
                    'git checkout feature src/Extra.kt', 'git checkout src/Bar.kt 2>&1',
                    'git checkout --ours -- src/Bar.kt', 'git checkout feature -- src/Extra.kt && git status'):
            self.assertIsNone(kind(cmd, self.repo), cmd)
        self.assertIsNone(kind(f'git -C {self.repo} checkout feature -- src/Bar.kt', "/"))

    def test_untracked_ignored_or_mixed_paths_ask(self):
        for cmd in ('git checkout feature -- src/New.kt', 'git checkout feature -- build.log',
                    'git checkout feature -- src/Bar.kt src/Foo.kt', 'git checkout feature -- src'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)

    def test_prompt_names_what_would_be_overwritten(self):
        reason = gate.verdict('git checkout feature -- src', self.repo)[1]
        self.assertIn("src/Foo.kt", reason)
        self.assertIn("src/New.kt", reason)
        self.assertNotIn("src/Bar.kt", reason)

    def test_paths_the_hook_cannot_check_ask(self):
        for cmd in (f'cd {self.repo} && git checkout HEAD -- src/Bar.kt', 'F=src/Bar.kt; git checkout HEAD -- "$F"',
                    'GIT_DIR=/elsewhere git checkout HEAD -- src/Bar.kt', 'git checkout HEAD -- src/{Bar,Baz}.kt',
                    'git -c core.worktree=/elsewhere checkout HEAD -- src/Bar.kt'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)
        with tempfile.TemporaryDirectory() as plain:     # not a repo: git does not answer
            self.assertEqual(kind('git checkout HEAD -- a.txt', plain), "ask")


class Restore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = worktree_repo()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.repo, ignore_errors=True)

    def test_overwriting_or_unchecked_forms_ask(self):
        for cmd in ('git restore src/Foo.kt', 'git restore --source=feature -- src/Foo.kt',
                    'git restore -SW src/Foo.kt', 'git restore --staged --worktree src/Foo.kt',
                    'git restore -s feature src/New.kt', 'git restore .', 'git restore -p',
                    'git restore --pathspec-from-file=/tmp/p', f'cd {self.repo} && git restore src/Bar.kt'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)

    def test_committed_paths_and_the_index_alone_pass(self):
        for cmd in ('git restore src/Bar.kt', 'git restore --source=feature -- src/Extra.kt',
                    'git restore -s feature lib', 'git restore -s1.0-patch src/Bar.kt',
                    'git restore --staged src/Foo.kt', 'git restore -S src/Foo.kt'):
            self.assertIsNone(kind(cmd, self.repo), cmd)


class ResetHard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = tempfile.mkdtemp(prefix="gate-reset-")
        run = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cls.repo,
                                        check=True, capture_output=True)
        run("init", "-q", "-b", "main")
        for n in ("a", "b"):
            run("commit", "-q", "--allow-empty", "-m", n)
        run("branch", "ahead")
        run("switch", "-q", "ahead")
        run("commit", "-q", "--allow-empty", "-m", "c")
        run("switch", "-q", "main")
        cls.dirty = worktree_repo()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.repo, ignore_errors=True)
        shutil.rmtree(cls.dirty, ignore_errors=True)

    def test_clean_tree_moving_forward_passes(self):
        for cmd in ('git reset --hard', 'git reset --hard ahead', 'git reset -q --hard ahead 2>&1',
                    'git reset --soft HEAD~1', 'git reset HEAD~1'):
            self.assertIsNone(kind(cmd, self.repo), cmd)

    def test_dropping_a_commit_or_a_change_asks(self):
        for cmd in ('git reset --hard HEAD~1', 'git reset --hard nowhere', f'cd {self.repo} && git reset --hard'):
            self.assertEqual(kind(cmd, self.repo), "ask", cmd)
        self.assertEqual(kind('git reset --hard', self.dirty), "ask")


class RecursiveRm(unittest.TestCase):
    def test_recursive_rm_asks_in_any_order_and_behind_launchers(self):
        for cmd in ('rm -rf build', 'rm -fr build', 'rm -r -f build', 'rm -R x', 'rm --recursive x',
                    'rm -f -r x', '/bin/rm -rf x', 'env rm -rf x', 'sudo rm -rf /tmp/x', 'ls | xargs rm -r',
                    'find . -name "*.tmp" -exec rm -rf {} +', 'cd x && rm -rf y', 'rm -iR x'):
            self.assertEqual(kind(cmd), "ask", cmd)

    def test_single_files_git_rm_and_mentions_pass(self):
        for cmd in ('rm file.txt', 'rm -f a.log', 'rm -i x', 'rm -- -r', 'git rm -r --cached dir',
                    'echo rm -rf x', 'grep -r rm .', 'trash build', 'find . -name x -delete',
                    'find . -name rm -print', 'find . -exec rm {} ; -print'):
            self.assertIsNone(kind(cmd), cmd)


class MavenClip(unittest.TestCase):
    def test_build_piped_into_tail_or_head_denied(self):
        for cmd in ('mvn test -pl app-module | tail -40', './mvnw -q install 2>&1 | head -100',
                    'cd x && mvn clean install | tail', 'mvn test | tee log | tail',
                    '(cd x && mvn test) | tail', '(mvn test && echo ok) | tail', 'timeout 600 mvn test | tail',
                    'mvn test |& tail'):
            self.assertEqual(kind(cmd), "deny", cmd)

    def test_non_builds_logs_and_later_commands_pass(self):
        for cmd in ('mvn help:evaluate -q -DforceStdout -Dexpression=project.version | tail -1',
                    'mvn dependency:tree | grep some-lib', 'mvn test -pl x > build.log 2>&1',
                    'mvn test > build.log 2>&1; tail -40 build.log', 'mvn test && tail -5 build.log',
                    'grep -r mvn . | tail'):
            self.assertIsNone(kind(cmd), cmd)


class SedWordBoundary(unittest.TestCase):
    def test_word_boundary_denied_also_behind_launchers(self):
        for cmd in (r"sed -i '' 's/\bold\b/new/g' a.kt", r'sed -E "s/\<old\>/new/" a', r"/usr/bin/sed -n '/\bx/p' f",
                    r"rg -l old | xargs sed -i '' 's/\bold\b/new/g'", r"cd x && sed 's/\<a/b/' f",
                    r"find . -name '*.kt' -exec sed -i '' 's/\bx/y/' {} +"):
            self.assertEqual(kind(cmd), "deny", cmd)

    def test_working_forms_and_mentions_pass(self):
        for cmd in (r"sed -i '' 's/[[:<:]]old[[:>:]]/new/g' a", r"perl -pi -e 's/\bold\b/new/g' a",
                    r"gsed -i 's/\bold\b/new/g' a", r"sed 's/a\\b/x/' f", r"echo sed '\b'",
                    r"grep -rn '\bsed\b' .", "sed -n '1,5p' f", "find . -name sed -print"):
            self.assertIsNone(kind(cmd), cmd)


class ZshParamFlag(unittest.TestCase):
    def test_parameter_flags_denied(self):
        for cmd in ('for s in ${(f)S}; do for t in ${(f)S}; do rg -q -w -- "$t" $s; done; done',
                    'for f in "${(@f)$(git diff --name-only)}"; do grep -c x "$f"; done',
                    'echo ${(j:,:)arr}', 'print -l ${(k)map}'):
            self.assertEqual(kind(cmd), "deny", cmd)

    def test_plain_expansions_pass(self):
        for cmd in ('echo ${HOME}', 'echo "${arr[@]}"', 'echo ${#arr}', 'echo $(ls)', "awk '{print $1}' f",
                    "rg -n '\\(@f\\)' cases", 'echo $((1 + 2))'):
            self.assertIsNone(kind(cmd), cmd)

    def test_hook_entry_reaches_a_command_without_git_or_rm(self):
        payload = json.dumps({"tool_input": {"command": "for s in ${(f)S}; do ls $s; done"}})
        out = subprocess.run([sys.executable, os.path.join(HERE, "bash-policy-gate.py")], input=payload,
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main(verbosity=1)
