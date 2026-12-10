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

# Versioning of the docs buckets, so a bad sync cannot destroy the archive. The roles that write
# them (site_archive in airflow-site-archive.tf, airflow_docs_publish in airflow-docs.tf) have
# s3:DeleteObject but not s3:DeleteObjectVersion: on a versioned bucket a delete, including the
# deletes of `aws s3 sync --delete`, only adds a delete marker, and an admin can restore the
# previous version for noncurrent_days. The buckets themselves are not managed here.
#
# Enabling versioning cannot be undone: it can only be suspended. A bucket has a single lifecycle
# configuration, so nothing else may manage one for these buckets, or the two overwrite each other.
resource "aws_s3_bucket_versioning" "docs" {
  for_each = local.site_archive_sites

  bucket = each.value.bucket
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "docs" {
  for_each = local.site_archive_sites

  bucket     = each.value.bucket
  depends_on = [aws_s3_bucket_versioning.docs]

  rule {
    id     = "expire-noncurrent-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    expiration {
      expired_object_delete_marker = true
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
