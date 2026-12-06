# Pull-based demo deployment (#52)

This is a fixed Linux/systemd controller, not an AI agent, a GitHub runner,
an inbound web service or a general root command executor. It uses the public
repository to read an explicit, immutable deployment request. No VPS SSH
key or root credential is stored in GitHub.

## Before bootstrap

- The main ruleset must remain active, without bypass actors: require PRs,
  block deletion/force-push, strict up-to-date status checks from GitHub
  Actions for quality, Python 3.10/3.12/3.14 and capacity.
- Create a separate active ruleset on the exact branch deploy-demo, without
  bypass actors: require PRs (0 approving reviews), block deletion and
  force-push. Do not require main-only checks on this manifest branch.
  Public effective-rule reads verify the required rule types; the operator
  must verify the access policy/bypass list in the GitHub UI. Repository
  administrators can change rulesets and are part of the trust boundary.
- Create a fine-grained GitHub PAT for this repository only, with
  Commit statuses: read/write (and the automatically required Metadata
  read-only permission). No Contents write, Actions write, SSH or admin
  permissions. Use a sensible expiry and renew locally when needed.
  Do not paste the token into chat, an issue, a URL or shell arguments.
  Status reports contain only the target SHA, fixed context and outcome.
- The existing active/enabled baseline must be 92290cc, with schema v13,
  private dedicated state and a ready enrolled runtime. The initial
  deploy-demo manifest has sequence 1, which is already consumed by
  bootstrap. No new application version is started by bootstrap.
- Run the pinned, reviewed install-cd.sh from its directory as root, once,
  on the host. The installer copies only trusted controller files and
  units; it is not a self-updater. It refuses to overwrite an existing
  installation. If it fails, inspect the partially installed files rather
  than deleting state or rerunning blindly.

## Normal release

1. Merge a fully reviewed application PR to protected main. Wait for both
   post-merge workflows to succeed for its exact SHA.
2. Open a PR targeting deploy-demo that changes only deploy/demo-request.json.
   Set schema=1, scope=demo, sequence greater than the last consumed
   sequence, sha equal to current main. Review and merge it.
3. The timer checks every five minutes after the previous run. It fetches
   the manifest from its pinned branch revision, validates the effective
   rules and full exact-SHA push-run evidence, tests the candidate in a
   separate DynamicUser network namespace without access to demo secrets
   or state, then rechecks approval before activation.
4. Only the dedicated service is stopped. A private, consistent SQLite
   snapshot is saved after clean stop. The candidate must use schema v13;
   schema migrations require a separate explicit procedure. The controller
   atomically changes a root-owned release symlink and starts the same
   systemd service. The existing token, enrollment, calendar, preferences,
   delivery ledger, and resource limits are retained.
5. The GitHub commit status context theatre-radar/demo-cd reports pending,
   success (45 seconds active and local ready/schema checks), failure
   (previous code restored and healthy), or error. This is a local service
   health check, not proof of actual Telegram delivery. The status
   credential is not passed to candidate processes. A failed status
   report remains on disk for retry without redeploying a consumed request.

## Failure and recovery

No automatic database restore or downgrade is performed: restoring an old
snapshot can repeat an already accepted notification. On a normal failed
activation the previous code is selected and restarted only if the
database is still compatible and runtime ready. A held or incompatible
state, interrupted activation or failed rollback leaves a persistent
pending marker. The service is stopped and the boot guard prevents
uncontrolled starts. Do not delete the marker or reset runtime holds to
force a restart. Inspect the previous/target paths, sanitized journal and
private database under the documented state-lock procedure before recovery.
A root-owned backup is retained for explicitly reviewed recovery only.

Pause CD without stopping the demo: systemctl disable --now
theatre-radar-deploy.timer (verify the one-shot service is not in progress;
do not kill it mid-activation). The demo continues using its selected
release unless an interrupted activation has intentionally stopped it.
The legacy checkout is never removed. Old staged releases are pruned
after a successful outcome, and three recent private snapshots retained.
The controller does not change the service unit's provider access or
resource policy and never executes candidate code as root. Application
code runs as the same dedicated demo user; trusted review remains required.

Live host bootstrap, a real GitHub-driven update, and independent
Telegram delivery acceptance remain required before #52/#38/#39 close.
