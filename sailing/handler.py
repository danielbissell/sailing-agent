"""AWS Lambda entry point: a second front door to run(), next to the CLI.

  event:   {"as_of": "2026-12-03"}   (optional; default is today in Seattle)
  returns: the answer, the verdict check, the trace and token counts, as JSON

The Anthropic API key lives in AWS Secrets Manager. The secret's ID comes from
the ANTHROPIC_SECRET_ID environment variable, set by the CDK stack.
"""
import os

import anthropic

from sailing import forecast
from sailing.agent import run, today_in_seattle

_client = None  # one client per Lambda container, reused while it stays warm


def get_client():
    """Read the key from Secrets Manager once, on a cold start, and build the client."""
    global _client
    if _client is None:
        import boto3  # built into the Lambda runtime; not needed for local runs
        secret = boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["ANTHROPIC_SECRET_ID"])
        _client = anthropic.Anthropic(api_key=secret["SecretString"])
    return _client


def handler(event, context):
    as_of = (event or {}).get("as_of") or today_in_seattle()
    # A warm container keeps module state between calls. Clear the forecast cache
    # so each run fetches a fresh forecast instead of reusing the last one.
    forecast._download.cache_clear()

    answer, result, problems = run(as_of, client=get_client())
    return {
        "as_of": as_of,
        "answer": answer,
        "check": {"passed": not problems, "problems": problems},
        "trace": result.trace,
        "thinking": result.thinking,
        "model_calls": result.model_calls,
        "tokens": {"input": result.input_tokens, "output": result.output_tokens},
    }
