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
"""Check that every IAM role of terraform/runs-on-access gets the deny-bedrock policy.

The policy is attached to the module's roles through a map in deny-bedrock.tf that names each role,
so a role added later is not covered unless it is added there as well. This fails when a
``resource "aws_iam_role"`` of the module is not referenced in deny-bedrock.tf.
"""

import re
import sys
from pathlib import Path

MODULE = Path("terraform/runs-on-access")
DENY_FILE = MODULE / "deny-bedrock.tf"
ROLE_RE = re.compile(r'^resource\s+"aws_iam_role"\s+"([A-Za-z0-9_-]+)"', re.MULTILINE)


def find_problems(module: Path = MODULE, deny_file: Path = DENY_FILE) -> list[str]:
    deny_text = deny_file.read_text()
    problems = []
    for tf in sorted(module.glob("*.tf")):
        for name in ROLE_RE.findall(tf.read_text()):
            if not re.search(rf"\baws_iam_role\.{re.escape(name)}\b", deny_text):
                problems.append(f"{tf}: aws_iam_role.{name} does not get the deny-bedrock policy")
    return problems


def main() -> int:
    problems = find_problems()
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(
            f"Add each role to aws_iam_role_policy_attachment.deny_bedrock in {DENY_FILE}.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
