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

# Bedrock is not used, so every Bedrock action is denied to every IAM user and to the apply role,
# the only role in this module with AdministratorAccess. IAM policies do not bind the root user,
# and a user created later is covered only after the next apply.
data "aws_iam_policy_document" "deny_bedrock" {
  statement {
    sid       = "DenyBedrock"
    effect    = "Deny"
    actions   = ["bedrock:*", "bedrock-agentcore:*", "bedrock-mantle:*"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "deny_bedrock" {
  name        = "deny-bedrock"
  description = "Denies every Amazon Bedrock action, including API-key (bearer token) calls"
  policy      = data.aws_iam_policy_document.deny_bedrock.json
}

data "aws_iam_users" "all" {}

resource "aws_iam_user_policy_attachment" "deny_bedrock" {
  for_each = data.aws_iam_users.all.names

  user       = each.value
  policy_arn = aws_iam_policy.deny_bedrock.arn
}

resource "aws_iam_role_policy_attachment" "flex_apply_deny_bedrock" {
  role       = aws_iam_role.flex_terraform["apply"].name
  policy_arn = aws_iam_policy.deny_bedrock.arn
}
