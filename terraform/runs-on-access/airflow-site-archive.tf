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

# Roles of apache/airflow-site-archive's sync workflows (github-to-s3.yml and s3-to-github.yml),
# one per docs site. Each is assumed only by the job's environment of that site, which the
# repository's .asf.yaml declares: docs-live is limited to main, which requires a reviewed pull
# request; docs-staging allows main and staging, and staging is not review-protected, so anyone
# who can push to staging can use the staging role.
locals {
  site_archive_repository_id = "632701846"
  site_archive_subject_prefixes = [
    "repo:apache/airflow-site-archive",
    "repo:apache@${local.github_owner_id}/airflow-site-archive@${local.site_archive_repository_id}",
  ]
  site_archive_sites = {
    live = {
      bucket          = "live-docs-airflow-apache-org"
      distribution_id = "E26P75MP9PMULE"
    }
    staging = {
      bucket          = "staging-docs-airflow-apache-org"
      distribution_id = "E197MS0XRJC5F3"
    }
  }
}

data "aws_iam_policy_document" "site_archive_trust" {
  for_each = local.site_archive_sites

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        for s in local.site_archive_subject_prefixes : "${s}:environment:docs-${each.key}"
      ]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_owner_id"
      values   = [local.github_owner_id]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_id"
      values   = [local.site_archive_repository_id]
    }
  }
}

resource "aws_iam_role" "site_archive" {
  for_each = local.site_archive_sites

  name                 = "airflow-site-archive-docs-${each.key}"
  description          = "Sync between apache/airflow-site-archive and the ${each.key} docs bucket"
  assume_role_policy   = data.aws_iam_policy_document.site_archive_trust[each.key].json
  # A full sync of every package can run for hours; the credentials are not refreshed during a
  # job, so the workflows may request up to 6 hours (role-duration-seconds).
  max_session_duration = 21600
}

data "aws_iam_policy_document" "site_archive" {
  for_each = local.site_archive_sites

  # No s3:prefix condition: scripts/transfer_utils.py calls HeadBucket, which is authorized as
  # ListBucket without a prefix.
  statement {
    sid       = "ListBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${each.value.bucket}"]
  }
  statement {
    sid     = "SyncObjects"
    actions = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [
      "arn:aws:s3:::${each.value.bucket}/docs/*",
      "arn:aws:s3:::${each.value.bucket}/registry/*",
    ]
  }
  statement {
    sid       = "InvalidateCache"
    actions   = ["cloudfront:CreateInvalidation"]
    resources = ["arn:aws:cloudfront::${local.account_id}:distribution/${each.value.distribution_id}"]
  }
}

resource "aws_iam_role_policy" "site_archive" {
  for_each = local.site_archive_sites

  name   = "docs-sync"
  role   = aws_iam_role.site_archive[each.key].name
  policy = data.aws_iam_policy_document.site_archive[each.key].json
}
