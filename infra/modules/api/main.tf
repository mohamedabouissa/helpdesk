# HTTP API with a Cognito JWT authorizer in front of the Ticket Lambda.

data "aws_iam_policy_document" "tickets" {
  statement {
    sid = "Tickets"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:Query",
      "dynamodb:Scan",
    ]
    resources = [var.table_arn, "${var.table_arn}/index/*"]
  }

  statement {
    sid       = "Attachments"
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${var.attachments_bucket_arn}/*"]
  }

  statement {
    sid       = "StatusEmails"
    actions   = ["sns:Publish"]
    resources = [var.updates_topic_arn]
  }
}

module "fn" {
  source = "../lambda"

  name = "${var.name_prefix}-tickets"
  source_files = {
    "handler.py"   = "${var.src_dir}/tickets/handler.py"
    "ticketlib.py" = "${var.src_dir}/common/ticketlib.py"
  }
  policy_json        = data.aws_iam_policy_document.tickets.json
  log_retention_days = var.log_retention_days
  alarm_topic_arn    = var.alarm_topic_arn

  environment = {
    TABLE_NAME         = var.table_name
    ATTACHMENTS_BUCKET = var.attachments_bucket
    UPDATES_TOPIC_ARN  = var.updates_topic_arn
    SLA_MINUTES        = jsonencode(var.sla_minutes)
  }
}

resource "aws_apigatewayv2_api" "this" {
  name          = "${var.name_prefix}-api"
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = var.allowed_origins
    allow_methods = ["GET", "POST", "PATCH", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.this.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = var.issuer_url
    audience = [var.client_id]
  }
}

resource "aws_apigatewayv2_integration" "tickets" {
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = module.fn.invoke_arn
  payload_format_version = "2.0"
}

locals {
  routes = [
    "GET /tickets",
    "POST /tickets",
    "GET /tickets/{id}",
    "PATCH /tickets/{id}",
    "POST /tickets/{id}/attachments",
  ]
}

resource "aws_apigatewayv2_route" "this" {
  for_each           = toset(local.routes)
  api_id             = aws_apigatewayv2_api.this.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.tickets.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

resource "aws_cloudwatch_log_group" "access" {
  name              = "/aws/apigateway/${var.name_prefix}-api"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      requestId = "$context.requestId"
      ip        = "$context.identity.sourceIp"
      route     = "$context.routeKey"
      status    = "$context.status"
      latencyMs = "$context.responseLatency"
      user      = "$context.authorizer.claims.email"
    })
  }

  default_route_settings {
    throttling_burst_limit = 50
    throttling_rate_limit  = 20
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = module.fn.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}
