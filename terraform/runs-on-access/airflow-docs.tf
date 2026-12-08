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

# Roles of apache/airflow's documentation workflows. Kept here, and applied by hand like the rest of
# this module, so that no workflow of either repository can change what they may do.
locals {
  # apache/airflow, not this repository: its own IDs and subject prefixes. The owner is the same
  # apache organization.
  airflow_repository_id = "33884891"
  # The immutable form is accepted for when apache/airflow opts into it; it does not emit it today.
  airflow_subject_prefixes = [
    "repo:apache/airflow",
    "repo:apache@${local.github_owner_id}/airflow@${local.airflow_repository_id}",
  ]
  # The docs-canary environment is limited to main by apache/airflow's .asf.yaml and has no
  # reviewers: the scheduled canary has nobody to approve it, so this role relies on main requiring
  # a reviewed pull request. Hence the narrow permissions below.
  airflow_docs_canary_subjects = [
    for s in local.airflow_subject_prefixes : "${s}:environment:docs-canary"
  ]
  airflow_docs_canary_bucket = "apache-airflow-docs"

  # The docs-publish environment is limited to main by apache/airflow's .asf.yaml. The workflow
  # that uses it (publish-artifacts-to-s3.yml) runs on workflow_run, so always from main; the
  # release and registry builds run without credentials and only hand it artifacts.
  airflow_docs_publish_subjects = [
    for s in local.airflow_subject_prefixes : "${s}:environment:docs-publish"
  ]
  # The same live and staging sites as airflow-site-archive.tf.
  airflow_docs_publish_prefixes = ["docs", "schemas", "manifest", "registry"]
}

data "aws_iam_policy_document" "airflow_docs_canary_trust" {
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
      values   = local.airflow_docs_canary_subjects
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_owner_id"
      values   = [local.github_owner_id]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_id"
      values   = [local.airflow_repository_id]
    }
  }
}

# The scheduled docs canary of apache/airflow (ci-image-checks.yml, job upload-docs-to-s3) syncs
# the docs built on main to the apache-airflow-docs bucket.
resource "aws_iam_role" "airflow_docs_canary" {
  name                 = "airflow-docs-canary-upload"
  description          = "Upload of the main docs canary build of apache/airflow to apache-airflow-docs"
  assume_role_policy   = data.aws_iam_policy_document.airflow_docs_canary_trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "airflow_docs_canary" {
  statement {
    sid       = "ListBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${local.airflow_docs_canary_bucket}"]
  }
  statement {
    sid       = "WriteObjects"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["arn:aws:s3:::${local.airflow_docs_canary_bucket}/*"]
  }
}

resource "aws_iam_role_policy" "airflow_docs_canary" {
  name   = "docs-canary-upload"
  role   = aws_iam_role.airflow_docs_canary.name
  policy = data.aws_iam_policy_document.airflow_docs_canary.json
}

data "aws_iam_policy_document" "airflow_docs_publish_trust" {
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
      values   = local.airflow_docs_publish_subjects
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_owner_id"
      values   = [local.github_owner_id]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_id"
      values   = [local.airflow_repository_id]
    }
  }
}

# apache/airflow's publish-artifacts-to-s3.yml publishes the release docs, the providers registry
# and packages metadata built by other workflows to the live or staging docs site.
resource "aws_iam_role" "airflow_docs_publish" {
  name                 = "airflow-docs-publish"
  description          = "Publishing of apache/airflow release docs and registry to the docs sites"
  assume_role_policy   = data.aws_iam_policy_document.airflow_docs_publish_trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "airflow_docs_publish" {
  statement {
    sid       = "ListBuckets"
    actions   = ["s3:ListBucket"]
    resources = [for site in local.site_archive_sites : "arn:aws:s3:::${site.bucket}"]
  }
  statement {
    sid     = "PublishObjects"
    actions = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = flatten([
      for site in local.site_archive_sites : [
        for prefix in local.airflow_docs_publish_prefixes : "arn:aws:s3:::${site.bucket}/${prefix}/*"
      ]
    ])
  }
  statement {
    sid     = "InvalidateCache"
    actions = ["cloudfront:CreateInvalidation"]
    resources = [
      for site in local.site_archive_sites :
      "arn:aws:cloudfront::${local.account_id}:distribution/${site.distribution_id}"
    ]
  }
}

resource "aws_iam_role_policy" "airflow_docs_publish" {
  name   = "docs-publish"
  role   = aws_iam_role.airflow_docs_publish.name
  policy = data.aws_iam_policy_document.airflow_docs_publish.json
}
