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

Sign-in to the AWS account through IAM Identity Center
=======================================================

Who can sign in to the account, and with what permissions. People sign in at the organization's
IAM Identity Center access portal with a passkey (Touch ID, a security key) and get credentials
that last one hour; nobody needs an IAM user or a long-lived access key. Identity Center runs in
``us-east-1``; the account's workloads are in ``us-east-2``.

This module is applied **by hand with the AccessAdmin permission set** (own state key
``tf-state/identity-center.tfstate``), never by a workflow: it decides who can reach the account,
so no workflow role may change it, and neither may RunsOnAdmin. Apply ``terraform/runs-on-access``
first, which defines the ``deny-bedrock`` policy the permission sets refer to.

Permission sets
---------------

``RunsOnReadOnly``
    Look up CloudTrail events, read service quotas, metrics, EC2 instances and Spot prices, the
    RunsOn CloudFormation stack and its logs, and inspect its own role. The read-only AWS access
    of coding agents uses it too: the sandbox's refresh script checks that the role it gets cannot
    change anything.
``RunsOnAdmin``
    ``AdministratorAccess``, for changing the infrastructure, including applying
    ``terraform/runs-on-access``, minus who can reach the account. It may not touch IAM Identity
    Center (permission sets, assignments, users), the organization or the account settings, change
    the Identity Center roles and SAML provider, or create IAM users, passwords and access keys.
    This account is the organization's management account, where service control policies do not
    apply, so these limits are an inline policy of the permission set. They stop direct changes,
    not a determined admin: a role created with full access could still be assumed. Give it only to
    the people who change the infrastructure.
``AccessAdmin``
    ``AdministratorAccess`` with no limits, for applying this module: who can sign in, and with
    which permission set. Give it only to the people who decide that.
``BillingReadOnly``
    ``AWSBillingReadOnlyAccess``: billing, credits, Cost Explorer and invoices, read-only, for the
    people who look after the credit requests. It is separate from ``RunsOnReadOnly`` so that the
    read-only sessions of coding agents do not see billing data. The Billing console accepts it
    only while the account setting "IAM user and role access to Billing information" is on; the
    root user turns it on under **Account**.

All of them deny every Amazon Bedrock action (``deny-bedrock``, as for every IAM user and role of
``terraform/runs-on-access``), and their sessions last one hour.

Adding a person
---------------

1. In the IAM Identity Center console (``us-east-1``), **Users → Add user**, with "Send an email to
   this user with password setup instructions". Identity Center asks them to register a passkey
   at their first sign-in.
2. Add their assignments to ``local.assignments`` in ``main.tf`` in a pull request.
3. After the merge, someone with AccessAdmin applies the module:

   .. code-block:: bash

      cd terraform/identity-center
      terraform init
      terraform plan -out=identity-center.tfplan
      terraform apply identity-center.tfplan

Removing a person is the same in reverse: remove their assignments, apply, then delete the user in
the console.

Using it
--------

The access portal lists the account and the permission sets each person has; **Management
console** opens the console. For the command line, use a tool that keeps the tokens in the
operating system's keychain rather than in ``~/.aws``, such as ``aws-vault``:

.. code-block:: ini

   [profile runs-on-ro]
   sso_start_url  = https://<portal>.awsapps.com/start
   sso_region     = us-east-1
   sso_account_id = <account id>
   sso_role_name  = RunsOnReadOnly
   region         = us-east-2

.. code-block:: bash

   aws-vault exec runs-on-ro -- aws sts get-caller-identity
   aws-vault login runs-on-ro    # the console
