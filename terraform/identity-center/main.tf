# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

# Who can sign in to the account, and with what permissions: IAM Identity Center permission sets and
# their assignments. People sign in at the access portal with a passkey and get short-lived
# credentials; nobody needs an IAM user or an access key.
locals {
  instance_arn      = tolist(data.aws_ssoadmin_instances.this.arns)[0]
  identity_store_id = tolist(data.aws_ssoadmin_instances.this.identity_store_ids)[0]
  account_id        = data.aws_caller_identity.current.account_id

  # Sessions end after an hour; signing in again is a passkey prompt.
  session_duration = "PT1H"

  permission_sets = {
    RunsOnReadOnly  = "Read-only access, as the runs-on-readonly IAM role"
    RunsOnAdmin     = "Full access to the infrastructure, except who can sign in"
    AccessAdmin     = "Full access, to change who can sign in (terraform/identity-center)"
    BillingReadOnly = "Read-only access to billing, credits and costs"
  }

  # Who gets which permission set in this account. Add the user in the Identity Center console
  # first (Users -> Add user): the console sends them an email to set a password and register a
  # passkey. Give RunsOnAdmin only to people who change the infrastructure, AccessAdmin only to the
  # people who apply this module, and BillingReadOnly to people who only look after the credits and
  # costs.
  assignments = {
    "potiuk/RunsOnReadOnly"    = { user = "potiuk", permission_set = "RunsOnReadOnly" }
    "potiuk/RunsOnAdmin"       = { user = "potiuk", permission_set = "RunsOnAdmin" }
    "potiuk/AccessAdmin"       = { user = "potiuk", permission_set = "AccessAdmin" }
    "onikolas/BillingReadOnly" = { user = "onikolas", permission_set = "BillingReadOnly" }
    "shahar/RunsOnReadOnly"    = { user = "shahar", permission_set = "RunsOnReadOnly" }
    "shahar/RunsOnAdmin"       = { user = "shahar", permission_set = "RunsOnAdmin" }
    "shahar/AccessAdmin"       = { user = "shahar", permission_set = "AccessAdmin" }
  }
}

data "aws_caller_identity" "current" {}

data "aws_ssoadmin_instances" "this" {}

data "aws_identitystore_user" "this" {
  for_each = toset([for a in local.assignments : a.user])

  identity_store_id = local.identity_store_id
  alternate_identifier {
    unique_attribute {
      attribute_path  = "UserName"
      attribute_value = each.value
    }
  }
}

resource "aws_ssoadmin_permission_set" "this" {
  for_each = local.permission_sets

  name             = each.key
  description      = each.value
  instance_arn     = local.instance_arn
  session_duration = local.session_duration
}

# What the agents' and maintainers' read-only sessions may do: look up CloudTrail events, read quotas,
# metrics and the RunsOn stack's state and logs, and inspect their own role (the sandbox's refresh
# script simulates its policy to make sure it is read-only).
data "aws_iam_policy_document" "runs_on_readonly" {
  statement {
    sid       = "cloudtraillookup0"
    actions   = ["cloudtrail:LookupEvents"]
    resources = ["*"]
  }
  statement {
    sid = "ReadQuotasMetricsDescribe"
    actions = [
      "servicequotas:GetServiceQuota",
      "servicequotas:ListServiceQuotas",
      "cloudwatch:GetMetricData",
      "cloudwatch:GetMetricStatistics",
      "cloudwatch:ListMetrics",
      "ec2:DescribeInstances",
      "ec2:DescribeInstanceTypes",
      "ec2:DescribeSpotPriceHistory",
      "cloudformation:DescribeStacks",
      "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }
  statement {
    sid       = "ReadRunsOnLogs"
    actions   = ["logs:FilterLogEvents", "logs:GetLogEvents"]
    resources = ["arn:aws:logs:us-east-2:${local.account_id}:log-group:*runs-on*"]
  }
  statement {
    sid     = "InspectOwnRole"
    actions = ["iam:GetRole", "iam:SimulatePrincipalPolicy"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/aws-reserved/sso.amazonaws.com/AWSReservedSSO_RunsOnReadOnly_*",
    ]
  }
}

resource "aws_ssoadmin_permission_set_inline_policy" "runs_on_readonly" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this["RunsOnReadOnly"].arn
  inline_policy      = data.aws_iam_policy_document.runs_on_readonly.json
}

resource "aws_ssoadmin_managed_policy_attachment" "runs_on_admin" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this["RunsOnAdmin"].arn
  managed_policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

# RunsOnAdmin runs the infrastructure but does not decide who can reach the account: that is
# AccessAdmin's job. This account is the organization's management account, where service control
# policies do not apply, so the limits sit in the permission set itself. They stop direct changes;
# they are not a hard boundary, since a role created with full access could still be assumed.
data "aws_iam_policy_document" "runs_on_admin_limits" {
  statement {
    sid    = "DenyIdentityCenterAndOrganization"
    effect = "Deny"
    actions = [
      "sso:*",
      "sso-directory:*",
      "identitystore:*",
      "identitystore-auth:*",
      "organizations:*",
      "account:*",
    ]
    resources = ["*"]
  }
  statement {
    sid         = "DenyChangingIdentityCenterRoles"
    effect      = "Deny"
    not_actions = ["iam:Get*", "iam:List*", "iam:SimulatePrincipalPolicy"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/aws-reserved/sso.amazonaws.com/*",
      "arn:aws:iam::${local.account_id}:saml-provider/*",
    ]
  }
  statement {
    sid    = "DenyLongLivedCredentials"
    effect = "Deny"
    actions = [
      "iam:CreateUser",
      "iam:CreateLoginProfile",
      "iam:UpdateLoginProfile",
      "iam:CreateAccessKey",
      "iam:UpdateAccessKey",
      "iam:CreateServiceSpecificCredential",
    ]
    resources = ["*"]
  }
}

resource "aws_ssoadmin_permission_set_inline_policy" "runs_on_admin_limits" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this["RunsOnAdmin"].arn
  inline_policy      = data.aws_iam_policy_document.runs_on_admin_limits.json
}

resource "aws_ssoadmin_managed_policy_attachment" "access_admin" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this["AccessAdmin"].arn
  managed_policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

# Billing, credits and cost data only, for the people who look after the credit requests. Kept out
# of RunsOnReadOnly, so that the read-only sessions of coding agents do not see billing data.
resource "aws_ssoadmin_managed_policy_attachment" "billing_readonly" {
  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this["BillingReadOnly"].arn
  managed_policy_arn = "arn:aws:iam::aws:policy/AWSBillingReadOnlyAccess"
}

# No Amazon Bedrock for anyone who signs in, as for every IAM user and role of
# terraform/runs-on-access. The deny-bedrock policy itself is defined there (deny-bedrock.tf), so
# that module is applied first.
resource "aws_ssoadmin_customer_managed_policy_attachment" "deny_bedrock" {
  for_each = local.permission_sets

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this[each.key].arn
  customer_managed_policy_reference {
    name = "deny-bedrock"
    path = "/"
  }
}

resource "aws_ssoadmin_account_assignment" "this" {
  for_each = local.assignments

  instance_arn       = local.instance_arn
  permission_set_arn = aws_ssoadmin_permission_set.this[each.value.permission_set].arn
  principal_id       = data.aws_identitystore_user.this[each.value.user].user_id
  principal_type     = "USER"
  target_id          = local.account_id
  target_type        = "AWS_ACCOUNT"
}
