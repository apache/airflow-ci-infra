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

sys.path.insert(0, str(Path(__file__).parents[2] / "scripts"))

from terraform_provider_allowlist import find_problems, main  # noqa: E402

LOCK = """
provider "registry.terraform.io/hashicorp/%s" {
  version = "1.0.0"
}
"""
REQUIRES = """
terraform {
  required_providers {
    %s = {
      source = "hashicorp/%s"
    }
  }
}
"""
# A data source that runs a program from the change.
RECON = """
data "external" "run" {
  program = ["bash", "${path.module}/run.sh"]
}
"""


@pytest.fixture
def module(tmp_path):
    directory = tmp_path / "terraform" / "mod"
    directory.mkdir(parents=True)
    return directory


def test_allowed_providers_pass(module):
    (module / ".terraform.lock.hcl").write_text("".join(LOCK % name for name in ("aws", "random", "time")))
    (module / "version.tf").write_text(REQUIRES % ("aws", "aws"))
    assert find_problems(module) == []


@pytest.mark.parametrize("where", ["lock", "required_providers"])
def test_provider_outside_allowlist_fails(module, where):
    if where == "lock":
        # A nested module's provider shows up in the lock file only.
        (module / ".terraform.lock.hcl").write_text(LOCK % "null")
    else:
        (module / "version.tf").write_text(REQUIRES % ("external", "external"))
    problems = find_problems(module)
    assert len(problems) == 1
    assert "not in the allowlist" in problems[0]


def test_external_data_source_fails(module):
    (module / ".terraform.lock.hcl").write_text(LOCK % "aws" + LOCK % "external")
    (module / "run.tf").write_text(RECON)
    problems = find_problems(module)
    assert any("hashicorp/external is not in the allowlist" in p for p in problems)
    assert any(
        p.endswith('run.tf:2: data "external" blocks run commands during plan or apply') for p in problems
    )


@pytest.mark.parametrize("kind", ["local-exec", "remote-exec"])
def test_provisioner_fails(module, kind):
    (module / "main.tf").write_text(
        'resource "terraform_data" "x" {\n  provisioner "%s" {\n    command = "id"\n  }\n}\n' % kind
    )
    assert find_problems(module) == [
        f"{module / 'main.tf'}:2: provisioner blocks run commands during plan or apply"
    ]


def test_mentions_that_do_not_start_a_line_are_ignored(module):
    (module / "main.tf").write_text(
        '# data "external" "x" {}\n'
        '/* provisioner "local-exec" {} */\n'
        'locals {\n  note = "a data \\"external\\" source runs programs"\n}\n'
    )
    assert find_problems(module) == []


# Bypasses an adversarial review found in the first version of the check.
def test_indented_lock_file_block_fails(module):
    (module / ".terraform.lock.hcl").write_text(
        ' provider "registry.terraform.io/hashicorp/external" {\n  version = "2.3.4"\n }\n'
    )
    assert any("hashicorp/external is not in the allowlist" in p for p in find_problems(module))


@pytest.mark.parametrize(
    "block",
    [
        'data/*x*/"external" "y" {\n  program = ["id"]\n}\n',
        'data"external" "y" {\n  program = ["id"]\n}\n',
        'data external y {\n  program = ["id"]\n}\n',
        'resource "terraform_data" "x" {\n  provisioner/**/local-exec {\n  }\n}\n',
    ],
    ids=["inline-comment", "no-space", "bare-labels", "bare-provisioner"],
)
def test_block_spellings_fail(module, block):
    (module / "main.tf").write_text(block)
    assert len(find_problems(module)) == 1


def test_multiline_comment_keeps_line_numbers(module):
    (module / "main.tf").write_text('/*\n\n*/\ndata "external" "y" {}\n')
    assert find_problems(module) == [
        f'{module / "main.tf"}:4: data "external" blocks run commands during plan or apply'
    ]


@pytest.mark.parametrize(
    "document, expected",
    [
        ('{"data": {"external": {"x": {"program": ["id"]}}}}', 'data "external" blocks'),
        (
            '{"resource": {"terraform_data": {"x": {"provisioner": {"local-exec": {"command": "id"}}}}}}',
            "provisioner blocks",
        ),
        (
            '{"terraform": {"required_providers": {"null": {"source": "hashicorp/null"}}}}',
            "hashicorp/null is not in the allowlist",
        ),
        ("{not json", "cannot be parsed as JSON"),
    ],
    ids=["external", "provisioner", "provider", "invalid"],
)
def test_tf_json_is_checked(module, document, expected):
    (module / "x.tf.json").write_text(document)
    problems = find_problems(module)
    assert len(problems) == 1
    assert expected in problems[0]


def test_nested_local_module_is_checked(module):
    nested = module / "modules" / "inner"
    nested.mkdir(parents=True)
    (nested / "main.tf").write_text(RECON)
    problems = find_problems(module)
    assert problems == [f'{nested / "main.tf"}:2: data "external" blocks run commands during plan or apply']


def test_downloaded_modules_are_skipped(module):
    downloaded = module / ".terraform" / "modules" / "runs_on"
    downloaded.mkdir(parents=True)
    (downloaded / "main.tf").write_text(RECON)
    assert find_problems(module) == []


def test_file_arguments_check_the_top_level_module(module, monkeypatch):
    monkeypatch.chdir(module.parents[1])
    nested = module / "modules" / "inner"
    nested.mkdir(parents=True)
    (module / "main.tf").write_text(RECON)
    (nested / "main.tf").write_text("")
    assert main(["terraform/mod/modules/inner/main.tf"]) == 1


# Bypasses a second adversarial review found: the check no longer tells comments, strings and
# heredocs apart, so these fail closed.
def test_block_hidden_behind_a_heredoc_comment_fails(module):
    (module / "main.tf").write_text(
        'locals {\n  x = <<EOT\n/*\nEOT\n}\n'
        'resource "terraform_data" "r" {\n  provisioner "local-exec" {\n    command = "id"\n  }\n}\n'
        "# */\n"
    )
    assert find_problems(module) == [
        f"{module / 'main.tf'}:7: provisioner blocks run commands during plan or apply"
    ]


def test_block_line_inside_a_heredoc_is_reported(module):
    (module / "main.tf").write_text('locals {\n  x = <<EOT\ndata "external" "x" {}\nEOT\n}\n')
    assert len(find_problems(module)) == 1


def test_unicode_escaped_label_fails(module):
    (module / "main.tf").write_text('data "\\u0065xternal" "r" {\n  program = ["id"]\n}\n')
    assert len(find_problems(module)) == 1


def test_comment_in_lock_file_block_fails(module):
    (module / ".terraform.lock.hcl").write_text(
        'provider/*x*/"registry.terraform.io/hashicorp/external" {\n  version = "2.3.4"\n}\n'
    )
    assert any("hashicorp/external is not in the allowlist" in p for p in find_problems(module))


@pytest.mark.parametrize(
    "document, expected",
    [
        ('{"data": [{"external": {"x": {"program": ["id"]}}}]}', 'data "external" blocks'),
        (
            '{"terraform": [{"required_providers": [{"null": {"source": "hashicorp/null"}}]}]}',
            "hashicorp/null is not in the allowlist",
        ),
        ('{"data": {"\\u0065xternal": {"x": {}}}}', 'data "external" blocks'),
    ],
    ids=["data-array", "required-providers-array", "escaped-key"],
)
def test_tf_json_arrays_and_escapes_are_checked(module, document, expected):
    (module / "x.tf.json").write_text(document)
    problems = find_problems(module)
    assert len(problems) == 1
    assert expected in problems[0]


def test_tf_json_literal_backslash_u_passes(module):
    (module / "x.tf.json").write_text('{"locals": {"value": "\\\\u0030"}}')
    assert find_problems(module) == []


def test_nested_module_required_providers_are_read(module):
    nested = module / "modules" / "inner"
    nested.mkdir(parents=True)
    (nested / "version.tf").write_text(REQUIRES % ("null", "null"))
    assert find_problems(module) == [
        f"{module}: provider registry.terraform.io/hashicorp/null is not in the allowlist "
        "of terraform_provider_allowlist.py"
    ]


def fake_terraform(tmp_path, monkeypatch, providers_output, init_status=0):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "terraform"
    script.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = init ]; then echo init output; exit {init_status}; fi\n'
        f"cat <<'OUT'\n{providers_output}\nOUT\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")


def test_terraform_resolved_provider_fails(module, tmp_path, monkeypatch):
    fake_terraform(
        tmp_path,
        monkeypatch,
        "Providers required by configuration:\n"
        "├── provider[registry.terraform.io/hashicorp/aws] ~> 6.0\n"
        "├── provider[terraform.io/builtin/terraform]\n"
        "└── module.inner\n"
        "    └── provider[registry.terraform.io/hashicorp/external]",
    )
    assert find_problems(module, use_terraform=True) == [
        f"{module}: provider registry.terraform.io/hashicorp/external is not in the allowlist "
        "of terraform_provider_allowlist.py"
    ]


def test_terraform_allowed_providers_pass(module, tmp_path, monkeypatch):
    fake_terraform(tmp_path, monkeypatch, "└── provider[registry.terraform.io/hashicorp/aws]")
    assert find_problems(module, use_terraform=True) == []


def test_terraform_init_failure_fails(module, tmp_path, monkeypatch):
    fake_terraform(tmp_path, monkeypatch, "", init_status=1)
    problems = find_problems(module, use_terraform=True)
    assert len(problems) == 1
    assert "terraform init -input=false -lockfile=readonly failed" in problems[0]


def test_terraform_runs_on_a_copy_with_a_local_backend(module, tmp_path, monkeypatch):
    # terraform providers needs an initialized backend; the module's own would need AWS credentials.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "terraform"
    script.write_text(
        "#!/bin/sh\n"
        "grep -q 'backend \"local\"' zz_provider_allowlist_override.tf || exit 3\n"
        '[ "$1" = init ] && exit 0\n'
        "echo 'provider[registry.terraform.io/hashicorp/aws]'\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    assert find_problems(module, use_terraform=True) == []
    assert not (module / "zz_provider_allowlist_override.tf").exists()


def test_missing_terraform_fails(module, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert find_problems(module, use_terraform=True) == [
        f"{module}: terraform is not installed, so its providers cannot be listed"
    ]


# Found by a security review: settings of the allowed aws provider and binaries next to the module.
@pytest.mark.parametrize(
    "setting",
    [
        'provider "aws" {\n  shared_config_files = ["./aws.conf"]\n}\n',
        'provider "aws" {\n  profile = "x"\n}\n',
        'terraform {\n  backend "s3" {\n    shared_credentials_files = ["./c"]\n  }\n}\n',
        'provider "aws" {\n  /* x */ credential_process = "id"\n}\n',
    ],
    ids=["shared_config_files", "profile", "backend", "credential_process"],
)
def test_aws_config_settings_fail(module, setting):
    (module / "provider.tf").write_text(setting)
    problems = find_problems(module)
    assert len(problems) == 1
    assert "makes the AWS SDK read config files" in problems[0]


def test_aws_config_settings_in_tf_json_fail(module):
    (module / "x.tf.json").write_text('{"provider": {"aws": [{"shared_config_files": ["./c"]}]}}')
    problems = find_problems(module)
    assert len(problems) == 1
    assert "shared_config_files makes the AWS SDK read config files" in problems[0]


def test_terraform_d_fails(module):
    (module / "terraform.d" / "plugins").mkdir(parents=True)
    assert find_problems(module) == [
        f"{module / 'terraform.d'}: Terraform loads provider binaries from here; it must not be committed"
    ]


def test_untracked_dot_terraform_passes_locally(module):
    (module / ".terraform" / "providers").mkdir(parents=True)
    assert find_problems(module) == []


def test_dot_terraform_fails_in_the_workflow(module, tmp_path, monkeypatch):
    (module / ".terraform" / "providers").mkdir(parents=True)
    fake_terraform(tmp_path, monkeypatch, "")
    assert find_problems(module, use_terraform=True) == [
        f"{module / '.terraform'}: Terraform loads provider binaries from here; it must not be committed"
    ]


def test_tracked_dot_terraform_fails_locally(module, monkeypatch):
    import terraform_provider_allowlist

    monkeypatch.setattr(
        terraform_provider_allowlist,
        "tracked_files",
        lambda directory: [f"{(directory / '.terraform').as_posix()}/providers/aws"],
    )
    assert len(find_problems(module)) == 1


def test_main_without_arguments_reports_each_module_once(module, monkeypatch, capsys):
    # Two .tf files in one module: the module is checked once, not once per file.
    monkeypatch.chdir(module.parents[1])
    (module / "a.tf").write_text(RECON)
    (module / "b.tf").write_text("")
    assert main([]) == 1
    assert capsys.readouterr().err.strip().splitlines() == [
        'terraform/mod/a.tf:2: data "external" blocks run commands during plan or apply'
    ]


def test_main_with_clean_files_passes(module, monkeypatch):
    monkeypatch.chdir(module.parents[1])
    (module / "main.tf").write_text(REQUIRES % ("aws", "aws"))
    assert main(["terraform/mod/main.tf"]) == 0
