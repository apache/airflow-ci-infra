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

mock_provider "aws" {}
mock_provider "random" {}
mock_provider "time" {}

override_module {
  target = module.runs_on
  outputs = {
    ingress  = { url = "https://normal.example.org" }
    platform = { cache = { bucket_name = "normal-cache" } }
    stack    = { getting_started = "normal" }
  }
}

override_module {
  target = module.release
  outputs = {
    ingress = { url = "https://release.example.org" }
  }
}

run "normal_only" {
  command = plan
  assert {
    condition     = output.release_entry_point == null && length(data.aws_ssm_parameter.release_license_key) == 0
    error_message = "The default deployment must not depend on a release stack or its license."
  }
}

run "release_enabled" {
  command = plan
  variables {
    enable_release_runners = true
  }
  assert {
    condition     = output.release_entry_point == "https://release.example.org" && output.entry_point == "https://normal.example.org"
    error_message = "Release registration must be independent of the normal stack."
  }
  assert {
    condition     = data.aws_ssm_parameter.release_license_key[0].name == "/runs-on-flex-release/license-key"
    error_message = "The release stack needs its own stack-scoped SSM parameter."
  }
}
