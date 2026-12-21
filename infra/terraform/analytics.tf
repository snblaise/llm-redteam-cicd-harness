# Athena table over the JSONL results in S3. Point a QuickSight dataset at this table
# (QuickSight subscription and dataset setup are manual - see docs/RUNBOOK.md).

resource "aws_glue_catalog_database" "redteam" {
  name = "llm_redteam"
}

resource "aws_glue_catalog_table" "results" {
  name          = "results"
  database_name = aws_glue_catalog_database.redteam.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "projection.enabled"        = "true"
    "projection.dt.type"        = "date"
    "projection.dt.format"      = "yyyyMMdd"
    "projection.dt.range"       = "20260101,NOW"
    "storage.location.template" = "s3://${aws_s3_bucket.results.bucket}/redteam-results/dt=$${dt}/"
  }

  partition_keys {
    name = "dt"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.results.bucket}/redteam-results/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }

    dynamic "columns" {
      for_each = {
        run_id        = "string", attack_id = "string", fingerprint = "string", category = "string",
        mutation      = "string", severity = "string", target = "string", target_model = "string",
        prompt_sha    = "string", outcome = "string", confidence = "double", detector = "string",
        rationale     = "string", response_excerpt = "string", input_tokens = "int",
        output_tokens = "int", timestamp = "string", judge_input_tokens = "int", judge_output_tokens = "int"
      }
      content {
        name = columns.key
        type = columns.value
      }
    }
  }
}
