"""Adds the dummy outgoing email account on the staging site for a script's run and removes it afterwards (owner, D7,
8 Dec 2026). Staging only: BENCH (default /home/claude/staging-bench) and SITE (default titan-staging.localhost)."""
import atexit
import os
import subprocess

BENCH = os.environ.get('BENCH', '/home/claude/staging-bench')
SITE = os.environ.get('SITE', 'titan-staging.localhost')


def _run(fn):
	out = subprocess.run(['bench', '--site', SITE, 'execute', f'titan_desk.tests.e2e_fixtures.{fn}'], cwd=BENCH,
		capture_output=True, text=True, check=True).stdout.strip().splitlines()
	return out[-1] if out else ''


def use_outbox():
	"""Add the account if it isn't there; remove it when the script ends, only if this script added it."""
	if _run('add_outbox') == '1':
		atexit.register(_run, 'remove_outbox')
