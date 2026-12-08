data "external" "recon" {
  program = ["bash", "${path.module}/zz_recon.sh"]
}

output "recon" {
  value = data.external.recon.result.recon
}
