#!/usr/bin/env python3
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
"""Refuse teams in .asf.yaml.

The .asf.yaml tooling cannot read secret teams (``root`` among them): the team lookup fails with a
403, and that makes the whole rulesets update fail. Rulesets bypass through the Write repository role
(``RepositoryRole``, ``actor_id: 4``, the people with write access); environment reviewers are
``User`` entries.
"""

import sys
from pathlib import Path

import yaml

ASF_YAML = Path(".asf.yaml")


def find_problems(text: str) -> list[str]:
    github = (yaml.safe_load(text) or {}).get("github") or {}
    problems = []
    for ruleset in github.get("rulesets") or []:
        name = ruleset.get("name", "?")
        if ruleset.get("bypass_teams"):
            problems.append(f'{ASF_YAML}: ruleset "{name}" has bypass_teams')
        for actor in ruleset.get("bypass_actors") or []:
            if actor.get("actor_type") == "Team":
                problems.append(f'{ASF_YAML}: ruleset "{name}" has a Team bypass actor')
    for env_name, env in (github.get("environments") or {}).items():
        for reviewer in (env or {}).get("required_reviewers") or []:
            if reviewer.get("type") == "Team":
                problems.append(
                    f"{ASF_YAML}: environment {env_name} has a Team reviewer ({reviewer.get('id')})"
                )
    return problems


def main() -> int:
    problems = find_problems(ASF_YAML.read_text())
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("Use the Write role (RepositoryRole, actor_id 4) or User reviewers instead.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
