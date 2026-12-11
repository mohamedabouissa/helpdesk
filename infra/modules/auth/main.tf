# Cognito sign-in: one user pool, a public web client, two groups, and the demo users.

resource "aws_cognito_user_pool" "this" {
  name                     = "${var.name_prefix}-users"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  admin_create_user_config {
    allow_admin_create_user_only = true # no public sign-up
  }

  password_policy {
    minimum_length    = 8
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }
}

resource "aws_cognito_user_pool_client" "web" {
  name         = "${var.name_prefix}-web"
  user_pool_id = aws_cognito_user_pool.this.id

  generate_secret               = false # browser app cannot keep a secret
  explicit_auth_flows           = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"

  id_token_validity      = 60
  access_token_validity  = 60
  refresh_token_validity = 1
  token_validity_units {
    id_token      = "minutes"
    access_token  = "minutes"
    refresh_token = "days"
  }
}

resource "aws_cognito_user_group" "requesters" {
  name         = "requesters"
  user_pool_id = aws_cognito_user_pool.this.id
  description  = "Open and track their own tickets"
}

resource "aws_cognito_user_group" "agents" {
  name         = "agents"
  user_pool_id = aws_cognito_user_pool.this.id
  description  = "See all tickets; assign, update and close them"
}

resource "aws_cognito_user" "demo" {
  for_each     = var.demo_users
  user_pool_id = aws_cognito_user_pool.this.id
  username     = each.key
  password     = var.demo_password

  attributes = {
    email          = each.key
    email_verified = "true"
  }

  message_action = "SUPPRESS" # don't email a temporary password
}

resource "aws_cognito_user_in_group" "demo" {
  for_each     = var.demo_users
  user_pool_id = aws_cognito_user_pool.this.id
  group_name   = each.value == "agents" ? aws_cognito_user_group.agents.name : aws_cognito_user_group.requesters.name
  username     = aws_cognito_user.demo[each.key].username
}
