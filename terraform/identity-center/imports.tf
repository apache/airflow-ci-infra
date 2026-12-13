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

# The permission sets and assignments were created by hand before this module existed. These blocks
# adopt them into the state on the first apply, which then only changes what differs from main.tf.
# Remove this file in a later pull request, once that apply has run.
locals {
  permission_set_ids = {
    RunsOnReadOnly = "ps-722383c9592b0680"
    RunsOnAdmin    = "ps-722362ec972da270"
  }
  permission_set_arns = {
    for name, id in local.permission_set_ids :
    name => "arn:aws:sso:::permissionSet/${split("/", local.instance_arn)[1]}/${id}"
  }
}

import {
  for_each = local.permission_set_arns
  to       = aws_ssoadmin_permission_set.this[each.key]
  id       = "${each.value},${local.instance_arn}"
}

import {
  to = aws_ssoadmin_permission_set_inline_policy.runs_on_readonly
  id = "${local.permission_set_arns["RunsOnReadOnly"]},${local.instance_arn}"
}

import {
  to = aws_ssoadmin_managed_policy_attachment.runs_on_admin
  id = "arn:aws:iam::aws:policy/AdministratorAccess,${local.permission_set_arns["RunsOnAdmin"]},${local.instance_arn}"
}

import {
  for_each = local.permission_set_arns
  to       = aws_ssoadmin_customer_managed_policy_attachment.deny_bedrock[each.key]
  id       = "deny-bedrock,/,${each.value},${local.instance_arn}"
}

import {
  for_each = local.assignments
  to       = aws_ssoadmin_account_assignment.this[each.key]
  id = join(",", [
    data.aws_identitystore_user.this[each.value.user].user_id, "USER", local.account_id, "AWS_ACCOUNT",
    local.permission_set_arns[each.value.permission_set], local.instance_arn,
  ])
}
