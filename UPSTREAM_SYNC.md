# Git workflow and safe installation

## Initial setup (Windows PowerShell or Git Bash)

Fork https://github.com/rg1989/sal-kal on GitHub (public forks of public projects are public). A fork is not needed to run locally, but helps preserve history. Alternatively, create a private repository by mirroring the upstream Git history if you do not want to publish code changes. Do not commit user databases, addresses, settings or downloads to either repo.

```bash
git clone https://github.com/YOUR_USERNAME/sal-kal.git
cd sal-kal
git remote add upstream https://github.com/rg1989/sal-kal.git
git fetch upstream
git switch -c personal/main 535ad8066bab121d32e7389c90fcdc33c8641fc4
# Copy sal-kal-personal-v0.1.patch to a location OUTSIDE the checkout.
git apply --check ../sal-kal-personal-v0.1.patch
git apply --index ../sal-kal-personal-v0.1.patch
git diff --cached --stat
git commit -m "Add personal clubs, credit benefits and conservative stacking"
git push -u origin personal/main
```

The patch is based on the exact uploaded archive, not a verified latest upstream checkout. If the base hash is not available, do not force the patch; resolve against the archived files or find the equivalent upstream commit. If branch already exists, use `git switch personal/main` rather than creating it again. The ZIP is a convenient source snapshot, not Git history. Prefer the patch if using Git. No credentials or remote account access have been used in preparing this release.

## Updating

```bash
git fetch upstream
git switch main
git merge --ff-only upstream/main
git push origin main
git switch personal/main
git merge main
# resolve conflicts if any; do not deploy until tests pass
```

Run the tests below in the checkout using Python 3.12 (or an environment with the project's dependencies).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$tests = 'test_personal','test_compare','test_deal_terms','test_promo_parse','test_commute','test_accounts','test_server'
foreach ($t in $tests) { & .\.venv\Scripts\python.exe "tests/$t.py"; if ($LASTEXITCODE -ne 0) { throw "Test failed: $t" } }
```

Also run `node --check app/static/app.js` and `node --check app/static/personal.js` if Node is installed. Test the settings modal and sample baskets manually. Push the merged personal branch only after tests.

Deploy from the personal checkout using the PowerShell instructions in PERSONAL_README.md (`SAL_KAL_SOURCE` points to the checkout). The installer copies code and preserves the installation's data directory; always stop and back up data before updating. The original installer defaults to upstream/main and would replace personal code if run without the source override. Never put the Git working copy inside the installation's replaceable app directory. Prefer separate install root `Sal-Kal-Personal`; if running alongside the upstream install, choose different ports and check shortcuts, since the upstream installer uses shared shortcut names.
