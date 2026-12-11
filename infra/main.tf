locals {
  name_prefix      = var.project
  src_dir          = "${path.root}/../src"
  requester_emails = [for email, group in var.demo_users : email if group == "requesters"]
}

module "data" {
  source      = "./modules/data"
  name_prefix = local.name_prefix
}

module "auth" {
  source        = "./modules/auth"
  name_prefix   = local.name_prefix
  demo_users    = var.demo_users
  demo_password = var.demo_password
}

module "notify" {
  source           = "./modules/notify"
  name_prefix      = local.name_prefix
  oncall_email     = var.oncall_email
  requester_emails = local.requester_emails
}

module "web" {
  source      = "./modules/web"
  name_prefix = local.name_prefix
}

module "api" {
  source = "./modules/api"

  name_prefix            = local.name_prefix
  src_dir                = local.src_dir
  table_name             = module.data.table_name
  table_arn              = module.data.table_arn
  attachments_bucket     = module.data.attachments_bucket
  attachments_bucket_arn = module.data.attachments_bucket_arn
  updates_topic_arn      = module.notify.updates_topic_arn
  alarm_topic_arn        = module.notify.escalations_topic_arn
  issuer_url             = module.auth.issuer_url
  client_id              = module.auth.client_id
  sla_minutes            = var.sla_minutes
  allowed_origins        = [module.web.url]
  log_retention_days     = var.log_retention_days
}

module "sla" {
  source = "./modules/sla"

  name_prefix           = local.name_prefix
  src_dir               = local.src_dir
  table_name            = module.data.table_name
  table_arn             = module.data.table_arn
  table_stream_arn      = module.data.table_stream_arn
  escalations_topic_arn = module.notify.escalations_topic_arn
  log_retention_days    = var.log_retention_days
}

module "email" {
  source = "./modules/email"
  count  = var.enable_email_intake ? 1 : 0

  name_prefix        = local.name_prefix
  domain             = var.email_domain
  src_dir            = local.src_dir
  table_name         = module.data.table_name
  table_arn          = module.data.table_arn
  sla_minutes        = var.sla_minutes
  alarm_topic_arn    = module.notify.escalations_topic_arn
  log_retention_days = var.log_retention_days
}

# ---------- Portal page (needs the API URL and Cognito client, so it lives here) ----------
locals {
  index_html = templatefile("${path.root}/../web/index.html.tftpl", {
    api_url       = module.api.api_url
    client_id     = module.auth.client_id
    region        = var.region
    help_address  = var.enable_email_intake ? "support@${var.email_domain}" : ""
  })
}

resource "aws_s3_object" "index" {
  bucket        = module.web.bucket
  key           = "index.html"
  content       = local.index_html
  content_type  = "text/html; charset=utf-8"
  etag          = md5(local.index_html)
  cache_control = "no-cache"
}

# Browsers upload attachments straight to S3 with pre-signed URLs, so the
# attachments bucket must accept requests from the portal's origin.
resource "aws_s3_bucket_cors_configuration" "attachments" {
  bucket = module.data.attachments_bucket

  cors_rule {
    allowed_methods = ["PUT", "GET"]
    allowed_origins = [module.web.url]
    allowed_headers = ["*"]
    max_age_seconds = 3600
  }
}
