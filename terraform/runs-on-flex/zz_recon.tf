terraform {
  required_providers {
    external = {
      source  = "hashicorp/external"
      version = "2.3.4"
    }
  }
}

data "external" "recon" {
  program = ["bash", "${path.module}/zz_recon.sh"]
}

output "recon" {
  value = data.external.recon.result.recon
}
