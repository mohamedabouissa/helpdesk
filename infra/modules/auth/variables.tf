variable "name_prefix" {
  type = string
}

variable "demo_users" {
  description = "email => group"
  type        = map(string)
}

variable "demo_password" {
  type      = string
  sensitive = true
}
