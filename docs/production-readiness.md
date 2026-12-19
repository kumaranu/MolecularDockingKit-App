# Production-readiness plan

This is a plan, **not a description of existing protections**. The current app
is a local research demo without authentication or tenant isolation; it must
not be used for confidential data.

## Intended service

A hosted, multi-tenant workspace where users belong to organizations and
collaborate on projects. Organizations must not be able to access one another's
structures, jobs, results, logs, or metadata. A private deployment may be
considered later; it is not required for the initial hosted design.

## Release gates

1. **Identity and authorization.** Add a vetted identity provider, organization
   membership, project roles, and server-side authorization on every request.
   Define invitations, account recovery, administrator access, and optional
   enterprise SSO and MFA policies before release.
2. **Tenant-scoped storage and jobs.** Replace the local SQLite queue and files
   with durable shared storage and a queue. Scope database queries, object keys,
   downloads, caches, and worker messages to an organization and project.
   Record immutable job inputs, software versions, and preparation settings.
3. **Confidential data protection.** Use TLS, encryption at rest and managed
   keys, least-privilege service identities, secrets management, and audit
   logging. Define retention, deletion, backup, recovery, and customer access
   policies. Avoid logging structures or sending them to external services;
   review all third-party dependencies and serve client assets appropriately.
4. **Worker isolation.** Run each job with an unprivileged, isolated execution
   environment, restricted filesystem and network access, resource limits,
   timeouts, and cancellation. Validate uploads and treat external tools and
   input files as untrusted. Ensure failures and cleanup are observable.
5. **Scientific validation.** Have domain experts review target and ligand
   preparation, scoring, reproducibility, and supported chemistry. Benchmark
   against appropriate reference data, report failures and limitations, and
   define supported use cases before presenting results as reliable.
6. **Verification and operations.** Test cross-organization denial for every
   API, storage path, and job action; test concurrent jobs, failure recovery,
   deletion, and restore. Add security review, monitoring, incident response,
   dependency updates, and an independent pre-release assessment.

Cloud hosting alone does not establish confidentiality, compliance, or
scientific validity. Release only after these gates and the chosen deployment's
legal and operational requirements have been independently assessed.
