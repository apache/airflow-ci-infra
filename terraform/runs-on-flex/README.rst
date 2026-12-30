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

RunsOn Flex — the runners from RunsOn's Terraform module
========================================================

This module deploys Airflow's RunsOn runners from RunsOn's
`Terraform module <https://github.com/runs-on/terraform-aws-runs-on>`_ (Flex, v3.5.1) into a VPC
this module creates with a public subnet in each of the three us-east-2 zones. It replaced the
``runs-on`` CloudFormation stack (RunsOn's template, ``terraform/runs-on`` until its retirement),
which served the jobs of ``apache/airflow`` until 2026-11-01.

Why this module
---------------

The CloudFormation template placed runners in the first two zones of the region, use2-az1 and
use2-az2 for this account, and had no parameter to change that. On 2026-10-30 those two zones
had the worst Spot capacity in the region for the runners' instance families:

=================================  ==========  ==========  ==========
Spot placement score (1-10)        use2-az1    use2-az2    use2-az3
=================================  ==========  ==========  ==========
x64, 8-16 vCPU (m5-m8 a/i)         1           1           9
x64, 4-8 vCPU                      2           1           8
arm64, 8-64 vCPU (m6g-m8g)         1           1           3
=================================  ==========  ==========  ==========

From 2026-10-25 to 2026-10-30 AWS reclaimed 911 of 16,145 Spot runners (5.6%), at the median
7 minutes after launch, and 30% of all runners ran on-demand. A third zone gives the Spot
allocator the pools where capacity is.

Files
-----

``network.tf``
    VPC (``vpc_cidr``, default ``10.3.0.0/16``), internet gateway, one public subnet per zone ID
    and an S3 gateway endpoint. No NAT: runners get public IPs.
``main.tf``
    The ``runs-on/runs-on/aws//modules/flex`` module with the settings carried over from the
    CloudFormation stack, the license-key lookup and the permissions boundary of the stack's roles.
``variables.tf``
    All variables have defaults: ``stack_name`` (``runs-on-flex``), ``runs_on_environment``
    (``flex``), ``github_organization``, ``alert_email``, ``enable_admin_routes``
    (``false``; ``true`` only while registering the GitHub App) and ``vpc_cidr``.
``state.tf``
    S3 backend ``airflow-ci-tfstate`` / ``tf-state/runs-on-flex.tfstate``.

How it differs from the retired CloudFormation stack
----------------------------------------------------

- **Environment.** The stack takes only jobs whose label carries ``env=flex``. A job without
  ``env`` targets RunsOn's default ``production`` environment, which no stack serves any more, so
  it stays queued.
- **Who creates the resources.** The CloudFormation stack was applied by a role that could only
  resubmit RunsOn's published template; CloudFormation's service role did the work. Here the
  ``runs-on-terraform-flex-apply`` role creates everything itself, with AdministratorAccess and
  the denies in `terraform/runs-on-access/runs-on-flex.tf <../runs-on-access/runs-on-flex.tf>`_:
  IAM writes only on ``runs-on-flex-*`` roles and only with the ``runs-on-flex-boundary``
  permissions boundary, only the two AWS-managed policies the module attaches, no S3 but the
  stack's cache bucket and this state, no role assumption, and us-east-2 only. Anything merged to
  ``main`` here and approved in the ``runs-on-prod`` environment can therefore change any non-IAM
  resource in us-east-2, not just this stack: review pull requests to this module as such.
- **Upgrades** bump the module ``version`` in ``main.tf`` (with the lock file), not a template
  URL. Before a bump, check the new release's IAM role names and managed-policy attachments
  against ``flex_iam_resources`` and ``flex_managed_policies`` in ``runs-on-access``.

Setup
-----

1. **Access (account admin, once).** Apply `terraform/runs-on-access <../runs-on-access/README.rst>`_:
   it adds the ``runs-on-terraform-flex-plan`` and ``-apply`` roles and the
   ``runs-on-flex-boundary`` policy.
2. **License key (manual, once).** The RunsOn license, under this stack's name. The module
   receives only the parameter's ARN, so the key never reaches Terraform state:

   .. code-block:: bash

       aws ssm put-parameter --region us-east-2 \
           --name /runs-on-flex/license-key \
           --type SecureString \
           --description "RunsOn license key for the runs-on-flex stack (GitHub organization apache)" \
           --value 'RUNS-ON-LICENSE-KEY'

3. **Create the stack.** Merge the pull request that adds this module; the
   ``Terraform (RunsOn Flex)`` workflow plans on ``main`` and applies once a reviewer approves
   ``runs-on-prod``. Set ``enable_admin_routes = true`` in that first change.
4. **GitHub App (with ASF Infra).** Open the ``entry_point`` output → **Register app**. This
   creates a private GitHub App for this stack; ASF Infra installs it on ``apache/airflow``. Then
   set ``enable_admin_routes`` back to ``false`` in a follow-up change.
5. **Point the jobs here.** In ``apache/airflow``, the RunsOn label templates in
   ``dev/breeze/src/airflow_breeze/global_constants.py`` carry ``/env=flex``. All jobs of a run
   must target the same stack: the stash actions keep image tars in the cache bucket of the stack
   that ran the job, so a job on another stack would not find them.

Locally, an account admin runs the same steps as the workflow::

    cd terraform/runs-on-flex
    terraform init
    terraform plan -out=runs-on-flex.tfplan
    terraform apply runs-on-flex.tfplan
    terraform output -raw getting_started

Not carried over yet
--------------------

- ``RUNS_ON_SPOT_FORCE_ZONE_SPREAD`` (RunsOn v3.5.0, beta) would spread Spot runners across the
  zones instead of letting the allocator pick; it can be set through ``extra_env_vars`` once the
  three zones have run for a while.
- ``prevent_destroy`` cannot be set on a module; a ``terraform destroy`` of this module is
  stopped only by review.

Release priority
----------------

Normal jobs use the existing ``flex`` environment. Release jobs use on-demand capacity there
until a second Flex stack is ready. The optional ``release`` environment has independent
provisioning workers, a separate cache bucket and its own GitHub App. Both stacks share the VPC,
EC2 API limits and regional quotas. Check on-demand vCPU and subnet headroom before enabling it.
This adds control plane costs and does not reserve EC2 capacity or preempt jobs.

1. Create the SecureString ``/runs-on-flex-release/license-key`` using the same procedure as
   for the normal stack. The stack's execution role can read only its own parameter.
2. Set ``enable_release_runners = true`` and temporarily ``enable_release_admin_routes = true``
   in the module's reviewed configuration. Check that the plan leaves the normal stack intact.
   Apply through the existing RunsOn Flex workflow, register the app at ``release_entry_point``
   and have ASF Infra install it on ``apache/airflow``. Disable the release admin routes again.
3. Verify an on-demand job with ``env=release`` on each architecture. Set the Airflow repository
   variable ``RUNS_ON_RELEASE_ENABLED=true`` and check a same-repository PR labelled
   ``priority:release`` alongside an ordinary PR. Confirm the release build and its tests
   use the same stash bucket. A label selects a runner and is not an authorization boundary.
4. To roll back, unset the repository variable first. Let active jobs finish before retiring
   the stack. Re-run the entire workflow if a partially repeated run needs the other cache.

Run ``terraform test`` after initialization to check both rollout states with mocked providers.
