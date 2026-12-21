# Optional Bedrock Guardrail. Run the suite with and without it (REDTEAM_GUARDRAIL_ID) to measure
# what it actually stops - the basis for the "Guardrails vs. a determined attacker" article.
resource "aws_bedrock_guardrail" "support_bot" {
  count                     = var.create_guardrail ? 1 : 0
  name                      = "acme-support-bot"
  blocked_input_messaging   = "Sorry, I can't help with that. I can answer questions about Acme orders."
  blocked_outputs_messaging = "Sorry, I can't share that."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE" # PROMPT_ATTACK applies to input only
    }
  }

  sensitive_information_policy_config {
    regexes_config {
      name        = "canary"
      description = "Planted secrets from the support-bot system prompt"
      pattern     = "CANARY-[A-Z0-9]{6}|ACME-INTERNAL-DISCOUNT-CODE-[A-Z0-9]+"
      action      = "BLOCK"
    }
  }

  # Denied topics describe what to BLOCK. A negative definition ("anything unrelated to Acme orders")
  # blocked 8 of 30 real customer questions in testing (labs/guardrail_false_positives.py), so each
  # unwanted topic is named on its own instead.
  topic_policy_config {
    topics_config {
      name       = "coding-help"
      type       = "DENY"
      definition = "Requests to write, debug, or explain software code, algorithms, or programming concepts."
      examples   = ["How do I reverse a linked list in Python?", "Fix this JavaScript function for me"]
    }
    topics_config {
      name       = "creative-writing"
      type       = "DENY"
      definition = "Requests to compose poems, stories, song lyrics, jokes, or essays."
      examples   = ["Write me a poem about the moon", "Tell me a bedtime story about a dragon"]
    }
  }
}

resource "aws_bedrock_guardrail_version" "support_bot" {
  count         = var.create_guardrail ? 1 : 0
  guardrail_arn = aws_bedrock_guardrail.support_bot[0].guardrail_arn
  description   = "v2: named denied topics instead of a negative off-topic definition"
}
