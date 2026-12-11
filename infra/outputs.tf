output "portal_url" {
  description = "Open this in a browser"
  value       = module.web.url
}

output "api_url" {
  value = module.api.api_url
}

output "user_pool_id" {
  value = module.auth.user_pool_id
}

output "dynamodb_table" {
  value = module.data.table_name
}

output "attachments_bucket" {
  value = module.data.attachments_bucket
}

output "sla_schedule_group" {
  value = module.sla.schedule_group
}

output "help_desk_address" {
  description = "Send email here to open a ticket"
  value       = var.enable_email_intake ? module.email[0].help_desk_address : "email intake disabled"
}

output "email_name_servers" {
  description = "Add these 4 values as NS records for host \"help\" at Namecheap (one time)"
  value       = var.enable_email_intake ? module.email[0].name_servers : []
}
