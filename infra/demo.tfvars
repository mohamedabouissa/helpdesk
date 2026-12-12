# Short SLAs so escalation happens on camera. Use together with terraform.tfvars:
#   terraform apply -var-file=terraform.tfvars -var-file=demo.tfvars
sla_minutes = {
  P1 = 2
  P2 = 10
  P3 = 30
  P4 = 60
}
