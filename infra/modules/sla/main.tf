# SLA timers:
#   DynamoDB Stream -> sla-scheduler Lambda -> one EventBridge Scheduler "at()" schedule per ticket
#   schedule fires   -> escalation Lambda -> if the ticket is still Open, alert the on-call agent

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_scheduler_schedule_group" "sla" {
  name = "${var.name_prefix}-sla"
}

# ---------- Escalation Lambda ----------
data "aws_iam_policy_document" "escalation" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [var.table_arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [var.escalations_topic_arn]
  }
}

module "escalation" {
  source = "../lambda"

  name = "${var.name_prefix}-escalation"
  source_files = {
    "handler.py"   = "${var.src_dir}/escalation/handler.py"
    "ticketlib.py" = "${var.src_dir}/common/ticketlib.py"
  }
  policy_json        = data.aws_iam_policy_document.escalation.json
  log_retention_days = var.log_retention_days
  alarm_topic_arn    = var.escalations_topic_arn

  environment = {
    TABLE_NAME            = var.table_name
    ESCALATIONS_TOPIC_ARN = var.escalations_topic_arn
  }
}

# ---------- Role that EventBridge Scheduler uses to invoke the escalation Lambda ----------
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.name_prefix}-scheduler-role"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name = "invoke-escalation"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = module.escalation.arn
    }]
  })
}

# ---------- SLA scheduler Lambda (reads the DynamoDB Stream) ----------
data "aws_iam_policy_document" "sla_scheduler" {
  statement {
    sid = "ReadStream"
    actions = [
      "dynamodb:DescribeStream",
      "dynamodb:GetRecords",
      "dynamodb:GetShardIterator",
      "dynamodb:ListStreams",
    ]
    resources = [var.table_stream_arn]
  }
  statement {
    sid     = "ManageSchedules"
    actions = ["scheduler:CreateSchedule", "scheduler:DeleteSchedule"]
    resources = [
      "arn:aws:scheduler:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:schedule/${aws_scheduler_schedule_group.sla.name}/*"
    ]
  }
  statement {
    sid       = "PassSchedulerRole"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.scheduler.arn]
  }
}

module "sla_scheduler" {
  source = "../lambda"

  name = "${var.name_prefix}-sla-scheduler"
  source_files = {
    "handler.py"   = "${var.src_dir}/sla_scheduler/handler.py"
    "ticketlib.py" = "${var.src_dir}/common/ticketlib.py"
  }
  policy_json        = data.aws_iam_policy_document.sla_scheduler.json
  log_retention_days = var.log_retention_days
  alarm_topic_arn    = var.escalations_topic_arn

  environment = {
    SCHEDULE_GROUP     = aws_scheduler_schedule_group.sla.name
    ESCALATION_ARN     = module.escalation.arn
    SCHEDULER_ROLE_ARN = aws_iam_role.scheduler.arn
  }
}

resource "aws_lambda_event_source_mapping" "stream" {
  event_source_arn               = var.table_stream_arn
  function_name                  = module.sla_scheduler.arn
  starting_position              = "LATEST"
  batch_size                     = 10
  maximum_retry_attempts         = 3
  bisect_batch_on_function_error = true
}
