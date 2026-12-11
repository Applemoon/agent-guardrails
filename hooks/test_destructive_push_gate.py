#!/usr/bin/env python3
"""Cases for destructive-push-gate.py: python3 hooks/test_destructive_push_gate.py"""

import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, "destructive-push-gate.py")
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("gate", GATE)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class Destructive(unittest.TestCase):
    def test_force_asks(self):
        for cmd in ('git push origin main -f', 'git push -uf origin x', 'git push origin +main',
                    'git push --force-with-lease=main:abc origin main', 'git push --forc origin main',
                    'git -C . push origin main --mirror', 'sudo git push -f origin main',
                    'git status && git push -f'):
            self.assertEqual(gate.reason_to_ask(cmd), gate.FORCE, cmd)

    def test_delete_asks(self):
        for cmd in ('git push origin -d old', 'git push origin :old', 'git push --prune origin'):
            self.assertEqual(gate.reason_to_ask(cmd), gate.DELETE, cmd)

    def test_plain_push_and_matching_refspec_pass(self):
        for cmd in ('git push origin main', 'git push -u origin feature', 'git push origin :', 'git push'):
            self.assertIsNone(gate.reason_to_ask(cmd), cmd)

    def test_comments_continuations_and_glued_operators_hide_nothing(self):
        for cmd in ('# cleanup\ngit push -f', 'git status # look\ngit push -f', "# don't ask\ngit push -f",
                    'echo a#b; git push -f', 'git push origin main \\\n --force', '# note \\\ngit push -f',
                    '(cd repo); git push -f'):
            self.assertEqual(gate.reason_to_ask(cmd), gate.FORCE, cmd)

    def test_substitutions_hide_nothing(self):
        for cmd in ('git push origin $(git branch --show-current) -f', 'out="$(git push -f 2>&1)"',
                    'git -C $(pwd) push -f', 'x="$(echo "a # b")"; git push -f'):
            self.assertEqual(gate.reason_to_ask(cmd), gate.FORCE, cmd)

    def test_heredoc_body_counts_only_when_a_shell_runs_it(self):
        for cmd in ('x=$(bash <<EOF\ngit push -f\nEOF\n)', 'cat <<EOF | sh\ngit push -f\nEOF',
                    "cat <<EOF\ndon't\nEOF\ngit push -f", 'cat <<EOF\n$(git push -f)\nEOF'):
            self.assertEqual(gate.reason_to_ask(cmd), gate.FORCE, cmd)
        for cmd in ("cat > n.md <<'EOF'\ngit push -f\nEOF", 'cat > s.sh <<EOF\ngit push -f\nEOF'):
            self.assertIsNone(gate.reason_to_ask(cmd), cmd)

    def test_commented_out_and_quoted_push_pass(self):
        for cmd in ('git status # git push -f', '# git push -f', 'git commit a -m "# git push -f"'):
            self.assertIsNone(gate.reason_to_ask(cmd), cmd)

    def test_unbalanced_quotes_fail_closed(self):
        self.assertEqual(gate.reason_to_ask('git push origin "main'), gate.UNPARSED)

    def test_unrelated_commands_pass(self):
        for cmd in ('git log --grep=push', 'git status -sb', 'echo high through length',
                    'git commit a.py -m "push gate"'):
            self.assertIsNone(gate.reason_to_ask(cmd), cmd)


class HookProtocol(unittest.TestCase):
    def run_hook(self, command):
        payload = json.dumps({"tool_input": {"command": command}})
        return subprocess.run([sys.executable, GATE], input=payload, capture_output=True, text=True, check=True).stdout

    def test_asks_through_stdin_and_stdout(self):
        answer = json.loads(self.run_hook("git push -f origin main"))["hookSpecificOutput"]
        self.assertEqual((answer["permissionDecision"], answer["permissionDecisionReason"]), ("ask", gate.FORCE))

    def test_says_nothing_to_a_plain_push(self):
        self.assertEqual(self.run_hook("git push origin main"), "")


if __name__ == "__main__":
    unittest.main(verbosity=1)
