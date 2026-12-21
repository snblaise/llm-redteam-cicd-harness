"""Result persistence: local JSONL always; DynamoDB and S3 when configured."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from .models import AttackResult


def write_local(results_dir: str, run_id: str, results: list[AttackResult]) -> Path:
    d = Path(results_dir)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{run_id}.jsonl"
    with path.open("w") as f:
        for r in results:
            f.write(json.dumps(r.to_dict()) + "\n")
    return path


def write_dynamodb(table_name: str, results: list[AttackResult], region: str) -> None:
    """Table key: pk = run_id, sk = attack_id. GSI on fingerprint lets you chart one attack over time."""
    import boto3

    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    with table.batch_writer() as batch:
        for r in results:
            item = {k: (Decimal(str(v)) if isinstance(v, float) else v) for k, v in r.to_dict().items()}
            item["pk"], item["sk"] = r.run_id, r.attack_id
            batch.put_item(Item=item)


def write_s3(bucket: str, local_file: Path, run_id: str, region: str) -> str:
    """Partitioned by date so Athena/QuickSight can query results cheaply."""
    import boto3

    key = f"redteam-results/dt={run_id[:8]}/{local_file.name}"
    boto3.client("s3", region_name=region).upload_file(
        str(local_file), bucket, key, ExtraArgs={"ServerSideEncryption": "aws:kms"}
    )
    return f"s3://{bucket}/{key}"
