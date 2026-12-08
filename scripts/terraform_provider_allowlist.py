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
"""Refuse Terraform providers and blocks that run arbitrary code during ``terraform plan``.

The ``Terraform (RunsOn Flex)`` workflow plans with AWS credentials. ``terraform plan`` runs every
provider the configuration needs and reads every data source, so a change that adds
``hashicorp/external`` (whose data source runs any program) would get the plan role's credentials.
Two checks:

Providers
    Every provider outside ``ALLOWED`` fails. With ``--terraform`` (the workflow's job without
    credentials) Terraform itself answers: ``terraform init -lockfile=readonly`` (on a copy, with a
    local backend) and ``terraform providers`` list every provider of the configuration and its
    nested modules, after Terraform's own parsing, so no spelling of a block hides one. A
    ``data "external"`` source always needs ``hashicorp/external``, so this is the check that
    matters at plan time. Without
    ``--terraform`` (prek, offline) the lock file, ``required_providers`` and ``*.tf.json`` are read
    with patterns, as a quick early warning.

Blocks
    A ``data "external"`` or ``provisioner`` block in any ``*.tf`` or ``*.tf.json`` file of the
    module or its nested local modules fails. Best effort: provisioners run only during apply, which
    the runs-on-prod environment gates. The raw text is scanned, with no attempt to tell comments,
    strings or heredocs apart (an HCL tokenizer written with patterns is what the first versions of
    this check got wrong), so a block hidden in a heredoc or a comment is reported, not missed; a
    line in a comment or heredoc that starts like such a block is reported too.

Settings and files
    ``credential_process``, ``shared_config_files``, ``shared_credentials_files`` and ``profile``
    anywhere in the configuration fail: they make the AWS SDK of the allowed aws provider (and of
    the s3 backend) read a config file whose ``credential_process`` runs any program. A
    ``terraform.d`` directory, or a committed ``.terraform`` one, fails too: Terraform loads
    provider binaries from both. The workflow also installs providers from the registry only
    (``.github/terraform.tfrc``).

None of these is the security boundary. A change that edits this script or the workflow can drop them;
the plan role trusts only the runs-on-plan environment, whose required reviewers are the boundary.
They make such a change fail visibly before anyone approves. A new provider is added to
``ALLOWED`` in a reviewed change of its own.

With file names (prek) it checks the top-level modules (``terraform/<name>``) those files belong
to; without, every module under ``terraform/``.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from terraform_lock_platforms import find_required_providers

ALLOWED = {
    "registry.terraform.io/hashicorp/aws",
    "registry.terraform.io/hashicorp/random",
    "registry.terraform.io/hashicorp/time",
    # terraform_data and terraform_remote_state; the provisioners of terraform_data run commands,
    # and those are checked below.
    "terraform.io/builtin/terraform",
}

# Inline comments may sit between a block's type and its labels.
_GAP = r"(?:\s|/\*.*?\*/)*"
CODE_RUNNING_BLOCKS = {
    'data "external"': re.compile(
        rf'^[ \t]*(?:/\*.*?\*/[ \t]*)*data{_GAP}(?:"external"|external\b)', re.MULTILINE | re.DOTALL
    ),
    "provisioner": re.compile(
        rf'^[ \t]*(?:/\*.*?\*/[ \t]*)*provisioner{_GAP}(?:"|[A-Za-z_])', re.MULTILINE | re.DOTALL
    ),
}
# The AWS SDK, in the aws provider and the s3 backend, reads the config files these settings name,
# and a credential_process line there runs any program, through an allowed provider.
AWS_CONFIG_SETTINGS = ("credential_process", "shared_config_files", "shared_credentials_files", "profile")
AWS_CONFIG_SETTING = re.compile(
    rf'^[ \t]*(?:/\*.*?\*/[ \t]*)*"?({"|".join(AWS_CONFIG_SETTINGS)})"?{_GAP}=', re.MULTILINE | re.DOTALL
)
# Terraform installs providers from <module>/terraform.d/plugins (an implicit local mirror) and
# reuses those already in <module>/.terraform/providers when the lock file's hashes match; the lock
# file is part of the change too, so a binary there could pose as hashicorp/aws.
LOCAL_PROVIDER_DIRECTORIES = ("terraform.d", ".terraform")
LOCKED_PROVIDER = re.compile(rf'^[ \t]*(?:/\*.*?\*/[ \t]*)*provider{_GAP}"([^"]+)"', re.MULTILINE | re.DOTALL)
TERRAFORM_PROVIDER = re.compile(r"provider\[([^\]]+)\]")
# HCL decodes these in quoted strings, block labels included: "external" is "external".
UNICODE_ESCAPE = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})")

TERRAFORM_ROOT = Path("terraform")


def decode_escapes(text: str) -> str:
    return UNICODE_ESCAPE.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), text)


def provider_address(source: str) -> str:
    return source if source.count("/") == 2 else f"registry.terraform.io/{source}"


def module_directories(filenames: list[str]) -> list[Path]:
    """The top-level modules (``terraform/<name>``) to check; their nested modules come with them."""
    if not filenames:
        return sorted(path for path in TERRAFORM_ROOT.iterdir() if path.is_dir())
    return sorted({Path(*Path(name).parts[:2]) for name in filenames})


def configuration_files(directory: Path) -> list[Path]:
    """Every file Terraform loads as configuration, in the module and its nested local modules."""
    return sorted(
        path
        for pattern in ("*.tf", "*.tf.json")
        for path in directory.rglob(pattern)
        if path.is_file() and ".terraform" not in path.relative_to(directory).parts
    )


def mappings(value: object) -> list[dict]:
    """Terraform JSON writes a block as an object, or as an array of objects."""
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def json_problems(tf_file: Path) -> tuple[set[str], list[str]]:
    """Providers and code-running blocks of a Terraform JSON configuration file."""
    try:
        document = json.loads(tf_file.read_text())
    except ValueError as error:
        return set(), [f"{tf_file}: cannot be parsed as JSON ({error}), so it cannot be checked"]
    providers: set[str] = set()
    problems: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, list):
            for value in node:
                walk(value)
            return
        if not isinstance(node, dict):
            return
        if any("external" in data for data in mappings(node.get("data"))):
            problems.append(f'{tf_file}: data "external" blocks run commands during plan or apply')
        if "provisioner" in node:
            problems.append(f"{tf_file}: provisioner blocks run commands during plan or apply")
        for setting in AWS_CONFIG_SETTINGS:
            if setting in node:
                problems.append(
                    f"{tf_file}: {setting} makes the AWS SDK read config files, whose"
                    " credential_process runs commands"
                )
        for required in mappings(node.get("required_providers")):
            for spec in required.values():
                for item in mappings(spec):
                    if isinstance(item.get("source"), str):
                        providers.add(provider_address(item["source"]))
        for value in node.values():
            walk(value)

    # json.loads has decoded \u escapes already, keys included.
    walk(document)
    return providers, problems


def offline_providers(directory: Path, files: list[Path]) -> set[str]:
    providers: set[str] = set()
    for nested in {path.parent for path in files if path.suffix == ".tf"} | {directory}:
        providers |= find_required_providers(nested)
    lock_file = directory / ".terraform.lock.hcl"
    if lock_file.exists():
        providers |= set(LOCKED_PROVIDER.findall(decode_escapes(lock_file.read_text())))
    return providers


def terraform_providers(directory: Path) -> tuple[set[str], list[str]]:
    """The providers Terraform itself resolves for the module and its nested modules.

    ``terraform providers`` also lists the providers of the state, so it needs an initialized
    backend, and ``init -backend=false`` is not enough. The module's backend (s3) would need AWS
    credentials, so Terraform runs on a copy of ``terraform/`` whose module gets a local backend
    through an override file; the checkout is left as it is.
    """
    if shutil.which("terraform") is None:
        return set(), [f"{directory}: terraform is not installed, so its providers cannot be listed"]
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch) / directory.parent.name
        # Relative module sources (../x) keep working; local provider directories, which are
        # checked on the checkout itself, are left out.
        shutil.copytree(directory.parent, root, ignore=shutil.ignore_patterns(*LOCAL_PROVIDER_DIRECTORIES))
        module = root / directory.name
        (module / "zz_provider_allowlist_override.tf").write_text('terraform {\n  backend "local" {}\n}\n')
        for command in (
            ["terraform", "init", "-input=false", "-lockfile=readonly"],
            ["terraform", "providers"],
        ):
            result = subprocess.run(command, cwd=module, capture_output=True, text=True)
            if result.returncode != 0:
                return set(), [f"{directory}: {' '.join(command)} failed:\n{result.stdout}{result.stderr}"]
    return set(TERRAFORM_PROVIDER.findall(result.stdout)), []


def tracked_files(directory: Path) -> list[str]:
    # Without git (or outside a repository) nothing counts as tracked; --terraform, in the workflow's
    # fresh checkout, checks the directories themselves.
    try:
        result = subprocess.run(
            ["git", "ls-files", "--", str(directory)], capture_output=True, text=True, check=False
        )
    except OSError:
        return []
    return result.stdout.splitlines() if result.returncode == 0 else []


def local_provider_problems(directory: Path, use_terraform: bool) -> list[str]:
    """Provider binaries the change could ship next to the configuration.

    In a fresh checkout (``--terraform``, the workflow) neither directory may exist at all; locally
    a maintainer's own ``.terraform`` is gitignored, so only what git tracks counts there.
    """
    problems = []
    tracked = tracked_files(directory)
    for name in LOCAL_PROVIDER_DIRECTORIES:
        path = directory / name
        prefix = f"{path.as_posix()}/"
        if any(file.startswith(prefix) for file in tracked) or (
            path.exists() and (use_terraform or name == "terraform.d")
        ):
            problems.append(f"{path}: Terraform loads provider binaries from here; it must not be committed")
    return problems


def find_problems(directory: Path, use_terraform: bool = False) -> list[str]:
    files = configuration_files(directory)
    providers = offline_providers(directory, files)
    problems: list[str] = local_provider_problems(directory, use_terraform)
    if use_terraform:
        resolved, terraform_problems = terraform_providers(directory)
        providers |= resolved
        problems += terraform_problems
    block_problems = []
    for tf_file in files:
        if tf_file.name.endswith(".tf.json"):
            json_providers, found = json_problems(tf_file)
            providers |= json_providers
            block_problems += found
            continue
        text = decode_escapes(tf_file.read_text())
        for name, pattern in CODE_RUNNING_BLOCKS.items():
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                block_problems.append(f"{tf_file}:{line}: {name} blocks run commands during plan or apply")
        for match in AWS_CONFIG_SETTING.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            block_problems.append(
                f"{tf_file}:{line}: {match.group(1)} makes the AWS SDK read config files, whose"
                " credential_process runs commands"
            )
    provider_problems = [
        f"{directory}: provider {provider} is not in the allowlist of {Path(__file__).name}"
        for provider in sorted(providers - ALLOWED)
    ]
    return problems + provider_problems + block_problems


def main(arguments: list[str]) -> int:
    use_terraform = "--terraform" in arguments
    filenames = [argument for argument in arguments if argument != "--terraform"]
    problems = [
        problem
        for directory in module_directories(filenames)
        for problem in find_problems(directory, use_terraform)
    ]
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
