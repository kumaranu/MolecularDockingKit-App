# Oracle CI/CD setup

This workflow deploys:

- merges to `main` to the `oracle-staging` GitHub environment;
- tags matching `v*` to the `oracle-production` GitHub environment.

It runs the Python tests first, packages the repository, transfers the archive,
backs up the current source, restarts the web and worker services, and
health-checks `https://moldockingkit.duckdns.org`.

Configure these GitHub repository variables:

- `ORACLE_HOST`: `170.9.27.117`;
- `ORACLE_USER`: `ubuntu`.

Configure these GitHub repository secrets:

- `ORACLE_SSH_KEY`: the private SSH key authorized on the instance;
- `ORACLE_KNOWN_HOSTS`: output from `ssh-keyscan -H 170.9.27.117`.

Generate the known-hosts line on the deployment machine:

```bash
ssh-keyscan -H 170.9.27.117
```

Store the complete output as `ORACLE_KNOWN_HOSTS`. The private key should be
created specifically for GitHub Actions and revoked if no longer needed. Store
the complete, unencrypted private key, including its `BEGIN` and `END` lines,
as `ORACLE_SSH_KEY` (not the `.pub` file or a base64-encoded copy). If SSH
configuration fails, replace the secret with the correct private key authorized
for `ORACLE_USER` on the instance.

Protect `oracle-production` as a GitHub Environment with required reviewers.
Protect `main` with required status checks before merge.

This is a staging deployment mechanism, not a security boundary. The existing
worker, account storage, and public identity configuration still require the
production-readiness and scientific validation gates.
