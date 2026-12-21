# Red-team loops can burn tokens quickly. Two independent brakes:
#   1. budget.max_total_tokens in harness.yaml stops a single run.
#   2. This AWS Budget alerts on the month's Bedrock spend.

resource "aws_sns_topic" "budget" {
  name              = "llm-redteam-budget"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "budget_email" {
  topic_arn = aws_sns_topic.budget.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_budgets_budget" "bedrock" {
  name         = "llm-redteam-bedrock"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["Amazon Bedrock"]
  }

  dynamic "notification" {
    for_each = [80, 100]
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = notification.value == 100 ? "FORECASTED" : "ACTUAL"
      subscriber_sns_topic_arns = [aws_sns_topic.budget.arn]
    }
  }
}
