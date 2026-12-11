output "name_servers" {
  description = "Add these as NS records for host \"help\" at Namecheap"
  value       = aws_route53_zone.this.name_servers
}

output "help_desk_address" {
  value = "support@${var.domain}"
}
