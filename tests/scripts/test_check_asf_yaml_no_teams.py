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
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from check_asf_yaml_no_teams import find_problems  # noqa: E402

CLEAN = """
github:
  rulesets:
    - name: "R"
      bypass_actors:
        - {actor_id: 4, actor_type: RepositoryRole, bypass_mode: always}
  environments:
    plan:
      required_reviewers:
        - {id: a, type: User}
"""


def test_repository_asf_yaml_passes():
    assert find_problems((ROOT / ".asf.yaml").read_text()) == []


def test_roles_and_users_pass():
    assert find_problems(CLEAN) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (CLEAN.replace('    - name: "R"\n', '    - name: "R"\n      bypass_teams: [root]\n'), "bypass_teams"),
        (CLEAN.replace("actor_type: RepositoryRole", "actor_type: Team"), "Team bypass actor"),
        (CLEAN.replace("{id: a, type: User}", "{id: a, type: Team}"), "Team reviewer"),
    ],
    ids=["bypass-teams", "team-actor", "team-reviewer"],
)
def test_teams_fail(text, expected):
    problems = find_problems(text)
    assert len(problems) == 1
    assert expected in problems[0]
