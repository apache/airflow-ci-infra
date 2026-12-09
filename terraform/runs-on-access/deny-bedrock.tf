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

# Bedrock is not used, so every Bedrock action is denied to every IAM user and to every role of
# this module. The roles of the runs-on-flex stack get the same deny from their permissions
# boundary (runs-on-flex.tf). IAM policies do not bind the root user, and a user created later is
# covered only after the next apply.
locals {
  bedrock_actions = ["bedrock:*", "bedrock-agentcore:*", "bedrock-mantle:*"]
}

data "aws_iam_policy_document" "deny_bedrock" {
  statement {
    sid       = "DenyBedrock"
    effect    = "Deny"
    actions   = local.bedrock_actions
    resources = ["*"]
  }
  # A long-term Bedrock API key is a service-specific credential of an IAM user, and the console
  # creates a new user for it, which this policy covers only after the next apply. Denying its
  # creation to every covered principal closes that gap.
  statement {
    sid       = "NoBedrockApiKeys"
    effect    = "Deny"
    actions   = ["iam:CreateServiceSpecificCredential"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "iam:ServiceSpecificCredentialServiceName"
      values   = ["bedrock.amazonaws.com"]
    }
  }
}

resource "aws_iam_policy" "deny_bedrock" {
  name        = "deny-bedrock"
  description = "Denies every Amazon Bedrock action and the creation of Bedrock API keys"
  policy      = data.aws_iam_policy_document.deny_bedrock.json
}

data "aws_iam_users" "all" {}

resource "aws_iam_user_policy_attachment" "deny_bedrock" {
  for_each = data.aws_iam_users.all.names

  user       = each.value
  policy_arn = aws_iam_policy.deny_bedrock.arn
}

# Every role of this module; the check-deny-bedrock-roles prek hook
# (scripts/check_deny_bedrock_roles.py) fails when a role is missing here.
resource "aws_iam_role_policy_attachment" "deny_bedrock" {
  for_each = merge(
    { for k, role in aws_iam_role.flex_terraform : "flex-${k}" => role.name },
    { for k, role in aws_iam_role.site_archive : "site-archive-${k}" => role.name },
    {
      usage-report = aws_iam_role.usage_report.name
      docs-canary  = aws_iam_role.airflow_docs_canary.name
      docs-publish = aws_iam_role.airflow_docs_publish.name
    },
  )

  role       = each.value
  policy_arn = aws_iam_policy.deny_bedrock.arn
}
