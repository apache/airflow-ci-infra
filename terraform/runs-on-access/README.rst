.. Licensed to the Apache Software Foundation (ASF) under one
   or more contributor license agreements.  See the NOTICE file
   distributed with this work for additional information
   regarding copyright ownership.  The ASF licenses this file
   to you under the Apache License, Version 2.0 (the
   "License"); you may not use this file except in compliance
   with the License.  You may obtain a copy of the License at

..   http://www.apache.org/licenses/LICENSE-2.0

.. Unless required by applicable law or agreed to in writing,
   software distributed under the License is distributed on an
   "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
   KIND, either express or implied.  See the License for the
   specific language governing permissions and limitations
   under the License.

AWS access for the RunsOn Terraform workflow
============================================

The IAM roles that let ``.github/workflows/terraform-runs-on-flex.yml`` plan and apply
`terraform/runs-on-flex <../runs-on-flex/README.rst>`_ without any stored AWS credential, the role
of the weekly usage report and the roles of other repositories' docs workflows. This module is applied **by hand by an account admin** (own state
key ``tf-state/runs-on-access.tfstate``) and never by the workflow, so the workflow cannot widen
its own permissions.

Roles
-----

``runs-on-terraform-flex-plan``
    Assumed only by jobs in the ``runs-on-plan`` environment, which runs a plan, of a pull request
    or of ``main``, only after a required reviewer other than the person who triggered it approves
    (``.asf.yaml``). It does not trust ``pull_request`` or ``refs/heads/main`` subjects: anyone who
    can push a branch or push to ``main`` controls the workflow that branch runs, and could run
    its own program in ``terraform plan``, for example through a ``data "external"`` source.
    Approving ``runs-on-plan`` runs the code of that run's
    commit with this role (every step of the job can request the OIDC token), so before approving
    check that the run's commit is the pull request's current head commit and that the run comes
    from ``terraform-runs-on-flex.yml``, and read the whole diff of that commit, not only
    ``terraform/``. The ``terraform-provider-allowlist`` prek hook, and the same check in a job
    without credentials ahead of the plan, fail on providers and blocks that run commands; they
    help the reviewer and are not the boundary. Changes to ``.asf.yaml``, ``.github/``,
    ``scripts/`` and ``terraform/`` need an approval from a code owner (``.github/CODEOWNERS``),
    who are the environments' reviewers. ``ReadOnlyAccess``, which refreshing the module's resources
    needs, with denies that keep secrets out of reach of a change that gets approved anyway: no S3
    object but this module's state, no ``kms:Decrypt`` through SSM (the ``aws/ssm`` key policy
    would otherwise let ``ssm:GetParameter`` return the plain license key), no Secrets Manager
    values and no instance user data (``ec2:DescribeInstanceAttribute``). Plans run with
    ``-lock=false``; the role writes nothing. Fork pull requests get no OIDC token and cannot use
    it. What an approved change can still read: names and metadata across the account, this
    module's state, and what refreshing reads anyway (Lambda function configuration, launch
    template versions with their user data).
``runs-on-terraform-flex-apply``
    Assumed only by jobs in the ``runs-on-prod`` environment, which ``.asf.yaml`` limits to
    ``main`` and to deployments approved by a required reviewer other than the person who
    triggered them. It creates the stack's resources itself. RunsOn documents only "admin rights"
    for deploying its stack, and the module's resource set changes between releases, so the role
    has ``AdministratorAccess`` with explicit denies on top (``runs-on-flex.tf``): IAM writes only
    to ``runs-on-flex-*`` roles and instance profiles and to service-linked roles, every role it
    creates must carry the ``runs-on-flex-boundary`` permissions boundary, only the two managed
    policies the module attaches, no ``sts:AssumeRole*``, no S3 but the stack's cache bucket
    (``runs-on-flex-cache-*``) and this module's state and lock file, and us-east-2 only (IAM,
    STS and Budgets are global). A module release that names an IAM role outside that prefix or
    attaches another managed policy fails its apply with ``AccessDenied`` until the lists in
    ``runs-on-flex.tf`` are extended.
``runs-on-flex-boundary``
    The permissions boundary of every role the stack creates, so the ceiling of what a Lambda
    function, an ECS task or a runner instance of the stack can do whatever its own policies say:
    no IAM writes, ``iam:PassRole`` and ``sts:AssumeRole`` only on the stack's own roles,
    us-east-2 only (plus the global endpoints the module's roles call), no Amazon Bedrock and no
    access to the ``airflow-ci-tfstate`` bucket.
``runs-on-usage-report``
    Assumed through GitHub OIDC by workflows running on ``main`` of ``apache/airflow-ci-infra``,
    for the weekly ``.github/workflows/runs-on-usage-report.yml``. It can only call
    ``cloudwatch:GetMetricData``, to compare the account's on-demand and Spot vCPU usage.
``airflow-docs-canary-upload`` (``airflow-docs.tf``)
    For ``apache/airflow``, not this repository: the scheduled docs canary
    (``ci-image-checks.yml``, job ``upload-docs-to-s3``) syncs the docs built on ``main`` to the
    ``apache-airflow-docs`` bucket. Assumed only by jobs in ``apache/airflow``'s ``docs-canary``
    environment (``repository_id`` ``33884891``), which its ``.asf.yaml`` limits to ``main``. The
    environment has no reviewers, because a scheduled run has nobody to approve it, so the role
    relies on ``main`` of ``apache/airflow`` requiring a reviewed pull request, and may only
    ``s3:ListBucket`` the bucket and ``s3:PutObject`` / ``s3:DeleteObject`` its objects. The bucket
    is encrypted with S3-managed keys (``AES256``), so the role needs no KMS permissions.
``airflow-docs-publish`` (``airflow-docs.tf``)
    For ``apache/airflow``: ``publish-artifacts-to-s3.yml`` publishes the release docs, the
    providers registry and the packages metadata that other workflows build to the
    ``live-docs-airflow-apache-org`` or ``staging-docs-airflow-apache-org`` bucket. It runs on
    ``workflow_run``, so always from ``main``, and the builds hand it artifacts without credentials.
    Assumed only by jobs in ``apache/airflow``'s ``docs-publish`` environment, which its
    ``.asf.yaml`` limits to ``main``. It may list both buckets, get, put and delete objects under
    ``docs/``, ``schemas/``, ``manifest/`` and ``registry/``, and invalidate both sites' CloudFront
    distributions.
``airflow-site-archive-docs-live`` and ``airflow-site-archive-docs-staging`` (``airflow-site-archive.tf``)
    For ``apache/airflow-site-archive`` (``repository_id`` ``632701846``): its ``github-to-s3.yml``
    and ``s3-to-github.yml`` sync the ``docs/`` and ``registry/`` prefixes between the repository
    and the ``live-docs-airflow-apache-org`` or ``staging-docs-airflow-apache-org`` bucket. Each role
    is assumed only by jobs in the repository's ``docs-live`` or ``docs-staging`` environment and
    may only list its bucket, get, put and delete objects under those two prefixes, and invalidate
    its own CloudFront distribution. The environments have no reviewers: ``docs-live`` is limited to
    ``main``, which requires a reviewed pull request without bypass; ``docs-staging`` also allows
    ``staging``, which is not review-protected, so anyone who can push to ``staging`` can use the
    staging role.
    Their sessions may last up to 6 hours (``max_session_duration`` 21600), because a full sync of
    every package runs for hours and a job's credentials are not refreshed.

The ``live-docs-airflow-apache-org`` and ``staging-docs-airflow-apache-org`` buckets are not
created here, but this module turns on their versioning and owns their lifecycle configuration
(``docs-buckets.tf``). None of the roles above has ``s3:DeleteObjectVersion``, so on these buckets
their deletes only add delete markers, and an admin can restore an object for 30 days after a bad
sync. Nothing else may set a lifecycle configuration on these buckets: a bucket has only one.

All trust policies pin the repository by its immutable GitHub IDs (``repository_owner_id``
``47359`` and ``repository_id`` ``321691041``), so a renamed or re-created repository cannot match
them. They accept two forms of the ``sub`` claim: the default ``repo:apache/airflow-ci-infra:...``
and the immutable ``repo:apache@47359/airflow-ci-infra@321691041:...``, which the repository would
emit if it were opted in; see `Switching to the immutable subject`_. The GitHub OIDC provider already exists in the account (it
is shared with ``apache/airflow``) and is only read here.

Policies
--------

``deny-bedrock`` (``deny-bedrock.tf``)
    Bedrock is not used, so this managed policy denies ``bedrock:*``, ``bedrock-agentcore:*`` and
    ``bedrock-mantle:*`` (the Mantle endpoint's API-key calls are not covered by ``bedrock:*``),
    and the creation of long-term Bedrock API keys (``iam:CreateServiceSpecificCredential`` for
    ``bedrock.amazonaws.com``). It is attached to every IAM user and to every role of this module
    (the ``check-deny-bedrock-roles`` prek hook fails on a role missing from the attachment in
    ``deny-bedrock.tf``); the stack's own roles get the same Bedrock deny from
    ``runs-on-flex-boundary``. It does not bind
    the root user or roles created outside this module (IAM Identity Center roles, for example), and
    a user created later is covered only after the next apply. Deleting an IAM user fails with
    ``DeleteConflict`` until the policy is detached from it.

Bootstrap order
---------------

1. The repository emits the default OIDC subject. The roles accept both subject forms and pin the
   repository by ID either way, see `Switching to the immutable subject`_.
2. Merge, so that ``.asf.yaml`` creates the ``runs-on-plan`` and ``runs-on-prod`` environments.
   This happens before the roles exist, so the first workflow run on ``main`` cannot assume them.
   A pull request whose plan job names ``runs-on-plan`` creates that environment, unprotected,
   when its workflow first runs, before ``.asf.yaml`` is merged; that is harmless only while no
   role trusts it, which is why step 3 is not optional.
3. Check that both environments exist with their protection rules before creating the roles. A
   missing or partly applied ``.asf.yaml`` block would let GitHub create an environment
   unprotected on first use, and each Terraform role trusts its environment alone:

   .. code-block:: bash

       for env in runs-on-plan runs-on-prod; do
           gh api "repos/apache/airflow-ci-infra/environments/$env" \
               --jq '{name: .name, rules: .protection_rules, policy: .deployment_branch_policy}'
       done
       gh api repos/apache/airflow-ci-infra/environments/runs-on-prod/deployment-branch-policies \
           --jq '[.branch_policies[].name]'

   Expect a ``required_reviewers`` rule with ``prevent_self_review`` on both, no branch policy on
   ``runs-on-plan`` and only ``main`` on ``runs-on-prod``; stop otherwise.
4. An account admin applies this module::

       cd terraform/runs-on-access
       terraform init
       terraform plan -out=runs-on-access.tfplan   # the roles, their policies and the boundary
       terraform apply runs-on-access.tfplan

   From then on the ``Terraform (RunsOn Flex)`` workflow plans and applies
   ``terraform/runs-on-flex``.

Adding the docs roles of other repositories
-------------------------------------------

For the ``apache/airflow`` docs canary and docs publish roles and the
``apache/airflow-site-archive`` roles. Each
role trusts one environment of its repository that has no reviewers, so the environment's branch
policy, and the review rule of those branches, are what protect the role. GitHub creates a missing
environment, without any protection, as soon as a workflow run on any branch names it: if a role
exists before its environment does, a pushed branch that names the environment creates it
unprotected and gets the role. So the environments come first, in their own ``.asf.yaml`` change,
and the roles are applied only after they are checked:

1. Merge, in each repository, a change that only declares the environments in ``.asf.yaml``. The
   change that switches the workflows to the roles comes after step 5.
2. Check each environment. Stop unless ``deployment_branch_policy`` shows
   ``custom_branch_policies: true`` and the branch policies are only ``main`` for ``docs-canary``,
   ``docs-publish`` and ``docs-live``, and ``main`` and ``staging`` for ``docs-staging``:

   .. code-block:: bash

       for env in airflow/docs-canary airflow/docs-publish airflow-site-archive/docs-live \
               airflow-site-archive/docs-staging; do
           repo=${env%/*} name=${env#*/}
           gh api "repos/apache/$repo/environments/$name" \
               --jq '{name: .name, rules: .protection_rules, policy: .deployment_branch_policy}'
           gh api "repos/apache/$repo/environments/$name/deployment-branch-policies" \
               --jq '[.branch_policies[].name]'
       done

3. Check that ``main`` of each repository requires a reviewed pull request
   (``gh api repos/apache/<repo>/rules/branches/main``: a ``pull_request`` rule) and which roles
   may bypass it: a role trusts what any of them push to ``main``.
4. Check that the buckets are in this account
   (``aws s3api get-bucket-location --bucket <bucket>`` with this account's credentials).
5. An account admin applies this module (``terraform plan`` shows only the new roles and their
   policies being added).
6. Merge the changes that switch the workflows to the roles, run each once, and only then delete
   the repositories' static AWS keys.

Moving the plan role to the runs-on-plan environment
----------------------------------------------------

For an account where the roles already exist and the plan role still trusts ``pull_request`` and
``refs/heads/main`` (before the move to environments):

1. Merge the change. ``.asf.yaml`` creates ``runs-on-plan``; the workflow's plan job uses it. Until
   step 3, plans fail at ``configure-aws-credentials``: their ``sub`` is now
   ``...:environment:runs-on-plan``, which the role does not trust yet. The pull request's own plan
   fails the same way, which is expected.
2. Check ``runs-on-plan`` as in step 3 of the bootstrap order. Stop if it has no
   ``required_reviewers`` rule: the role is about to trust it alone. This pull request's own plan
   run creates the environment unprotected before the merge, and ASF Infra could not confirm that
   ``.asf.yaml`` then adds the protection rules to an environment that already exists; if it did
   not, delete the environment and let ``.asf.yaml`` create it again.
3. An account admin applies this module by hand (``terraform plan`` shows the plan role's trust
   policy and its guardrails policy changing in place).
4. Re-run a plan, approve ``runs-on-plan``, and check that it is green.

Switching to the immutable subject
----------------------------------

The ID conditions already protect against a renamed or re-created repository, so this is cleanup,
not a security fix, and it is not possible today: ``github.oidc_subject`` in ``.asf.yaml`` fails,
because GitHub refuses the tooling's token (403 on the subject-template endpoint), and that failure
makes every later push re-run the github feature. If ASF Infra can set the template, once
``use_immutable_subject`` is enabled
(``gh api repos/apache/airflow-ci-infra/actions/oidc/customization/sub`` shows
``sub_claim_prefix`` as ``repo:apache@47359/airflow-ci-infra@321691041``), the tokens change form at
once and the roles keep working because they trust both. After one green pull-request plan and one
green apply on ``main`` with the new form:

1. Remove ``"repo:apache/airflow-ci-infra"`` from ``github_subject_prefixes`` in ``main.tf`` and
   shorten the comment above it.
2. Drop this section and the two-forms sentence above; make step 1 of the bootstrap order a plain
   prerequisite again.
3. An account admin applies this module by hand (``terraform plan`` shows only the two trust
   policies changing in place). The pull-request plan check is green before that apply, because
   both forms are still trusted; re-run it afterwards.
