<!--
 Licensed to the Apache Software Foundation (ASF) under one
 or more contributor license agreements.  See the NOTICE file
 distributed with this work for additional information
 regarding copyright ownership.  The ASF licenses this file
 to you under the Apache License, Version 2.0 (the
 "License"); you may not use this file except in compliance
 with the License.  You may obtain a copy of the License at

   http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing,
 software distributed under the License is distributed on an
 "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
 KIND, either express or implied.  See the License for the
 specific language governing permissions and limitations
 under the License.
-->

# AGENTS instructions

## Terraform lock files

Every Terraform module under `terraform/` commits its `.terraform.lock.hcl`, and the lock file
must hold provider checksums for Linux (the CI runners) and macOS (maintainers' machines). The
workflows run `terraform init -lockfile=readonly`, which fails on a platform the lock file does
not cover. `terraform init` alone records only the platform it runs on.

Whenever a pull request adds a module, adds a provider or changes a provider version, generate
the lock file for all platforms and commit it in the same pull request:

```bash
cd terraform/<module>
terraform init -backend=false
terraform providers lock -platform=linux_amd64 -platform=darwin_arm64 -platform=darwin_amd64
```

The `terraform-lock-platforms` prek hook (`scripts/terraform_lock_platforms.py`) checks this on
every commit that touches a module, and in the `prek` workflow on every pull request. Where
`terraform` is installed it runs the commands above itself and fails the commit, so you review and
commit the regenerated lock file. If `terraform` cannot reach the registry (in an agent sandbox, for
example), ask the user to run the commands; never hand-edit the checksums.

## No teams in .asf.yaml

Never name a GitHub team in `.asf.yaml` (`bypass_teams`, a `Team` bypass actor or a `Team`
environment reviewer). The .asf.yaml tooling cannot read secret teams such as `root`: the team
lookup fails with a 403 ("Resource not accessible by personal access token"), and that failure
makes the whole rulesets update fail, so none of the rulesets in the file are applied. A ruleset that
needs a bypass uses the Write repository role (raw payload, `actor_type: RepositoryRole`,
`actor_id: 4`: the people with write access), as the prek ruleset does; GitHub rulesets cannot name
individual users as bypass actors. Rules that must bind everyone, such as the branch deletion and
force-push rules, have no bypass at all. Environment reviewers are `User` entries. The `check-asf-yaml-no-teams` prek hook
(`scripts/check_asf_yaml_no_teams.py`) refuses teams.

After a change to `.asf.yaml` is merged, check that it was applied: the tooling reports errors by
mail ("Error while running github feature from main:.asf.yaml") to the committer and the commits
list, not on the pull request.
